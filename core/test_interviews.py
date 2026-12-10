import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from core.models import (
    AnswerEvaluation, Candidate, Department, InterviewAnswer, InterviewQuestionSet,
    InterviewSession, JobPosition, ScreeningResult,
)
from core.services import InterviewSessionService as Service
from core.services.pipeline_service import PipelineService
from core.services.whatsapp import WhatsAppService


class InterviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        department = Department.objects.create(name="Engineering")
        cls.job = JobPosition.objects.create(
            department=department, title="Backend Engineer", description="Build APIs."
        )
        cls.candidate = Candidate.objects.create(
            full_name="Test Candidate", email="candidate@example.test", phone="+962791234567"
        )

    def screening(self, recommendation="proceed"):
        return ScreeningResult.objects.create(
            candidate=self.candidate, job_position=self.job, score=80,
            recommendation=recommendation, summary="Test screening",
        )

    def questions(self, screening=None):
        return InterviewQuestionSet.objects.create(
            candidate=self.candidate, job_position=self.job,
            screening_result=screening or self.screening(),
            technical_questions=["Explain transactions."],
            behavioral_questions=["Describe teamwork."],
            follow_up_questions=["What did you learn?"],
        )

    def session(self):
        self.questions()
        return Service.send_invite(self.candidate, self.job, "whatsapp:+962791234568")[0]

    def test_phone_normalization(self):
        self.assertEqual(Service.normalize_phone("whatsapp:+962 79-123 4567"), "+962791234567")
        self.assertEqual(Service.normalize_phone("962791234567"), "+962791234567")
        for phone in ("", "abc", "+962oops", "0791234567"):
            with self.subTest(phone=phone), self.assertRaises(ValueError):
                Service.normalize_phone(phone)

    def test_missing_screening_and_questions(self):
        with self.assertRaisesMessage(ValueError, "Run screening first"):
            Service.send_invite(self.candidate, self.job)
        self.screening()
        with self.assertRaisesMessage(ValueError, "No interview questions"):
            Service.send_invite(self.candidate, self.job)

    def test_rejected_candidate_cannot_be_invited(self):
        self.questions()
        self.screening("reject")
        with self.assertRaisesMessage(ValueError, "rejected"):
            Service.send_invite(self.candidate, self.job)
        self.assertEqual(InterviewSession.objects.count(), 0)

    def test_hold_can_be_invited(self):
        self.questions(self.screening("hold"))
        session, text = Service.send_invite(self.candidate, self.job)
        self.assertEqual(session.status, "invited")
        self.assertIn("Reply START", text)

    def test_questions_must_match_latest_screening(self):
        self.questions()
        self.screening()
        with self.assertRaisesMessage(ValueError, "latest screening"):
            Service.send_invite(self.candidate, self.job)

    def test_missing_phone(self):
        self.questions()
        Candidate.objects.filter(pk=self.candidate.pk).update(phone="")
        with self.assertRaisesMessage(ValueError, "no phone"):
            Service.send_invite(self.candidate, self.job)

    def test_no_second_active_invitation(self):
        self.session()
        with self.assertRaisesMessage(ValueError, "active interview"):
            Service.send_invite(self.candidate, self.job)
        self.assertEqual(InterviewSession.objects.count(), 1)

    def test_shared_phone_cannot_get_two_active_sessions(self):
        self.session()
        other = Candidate.objects.create(full_name="Other", email="other@example.test", phone="+962 79-1234567")
        screening = ScreeningResult.objects.create(
            candidate=other, job_position=self.job, score=80, recommendation="hold", summary="Test"
        )
        InterviewQuestionSet.objects.create(
            candidate=other, job_position=self.job, screening_result=screening,
            technical_questions=["Question?"],
        )
        with self.assertRaisesMessage(ValueError, "phone number already"):
            Service.send_invite(other, self.job)

    def test_empty_or_invalid_questions_are_refused(self):
        question_set = self.questions()
        for items in ([], [""], [123], "not a list"):
            question_set.technical_questions = items
            question_set.behavioral_questions = []
            question_set.follow_up_questions = []
            question_set.save()
            with self.subTest(items=items), self.assertRaises(ValueError):
                Service.send_invite(self.candidate, self.job)

    def test_snapshot_and_full_conversation_survive_reload(self):
        session = self.session()
        self.assertEqual(session.hr_number, "whatsapp:+962791234568")
        session.question_set.technical_questions = ["Changed later"]
        session.question_set.save()
        self.assertEqual(Service.find_active_session("whatsapp:+962 791234567").pk, session.pk)
        self.assertIsNone(Service.find_active_session("invalid"))
        self.assertFalse(Service.record_reply(session, "hello")["finished"])
        self.assertEqual(session.status, "invited")
        self.assertEqual(session.answers.count(), 0)
        result = Service.record_reply(session, " sTaRt ")
        self.assertIn("Question 1 of 3 (technical)", result["reply"])
        self.assertIn("Explain transactions.", result["reply"])
        self.assertEqual(session.status, "in_progress")
        self.assertIsNotNone(session.started_at)
        self.assertIn("Question 1", Service.record_reply(session, "  ")["reply"])
        self.assertEqual(session.answers.count(), 0)
        for index, answer in enumerate(("Atomic writes", "We collaborated", "Communicate clearly")):
            session = InterviewSession.objects.get(pk=session.pk)
            result = Service.record_reply(session, answer)
            self.assertEqual(session.current_index, index + 1)
            self.assertEqual(result["finished"], index == 2)
        self.assertEqual(session.status, "completed")
        self.assertIsNotNone(session.completed_at)
        self.assertIn("Thank you", result["reply"])
        self.assertIsNone(Service.find_active_session(session.candidate_number))
        self.assertEqual(list(session.answers.values_list("order", flat=True)), [1, 2, 3])
        self.assertEqual(list(session.answers.values_list("category", flat=True)), ["technical", "behavioral", "follow_up"])
        with self.assertRaisesMessage(ValueError, "no longer"):
            Service.record_reply(session, "extra answer")
        self.assertEqual(session.answers.count(), 3)

    def test_answer_write_rolls_back_if_progress_save_fails(self):
        session = self.session()
        Service.record_reply(session, "START")
        with patch.object(InterviewSession, "save", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                Service.record_reply(session, "Answer")
        session.refresh_from_db()
        self.assertEqual(session.current_index, 0)
        self.assertEqual(session.answers.count(), 0)

    def test_unique_answer_order_enforced_by_database(self):
        session = self.session()
        Service.record_reply(session, "START")
        Service.record_reply(session, "Answer")
        with self.assertRaises(IntegrityError), transaction.atomic():
            InterviewAnswer.objects.create(
                session=session, order=1, category="technical", question_text="Q", answer_text="Duplicate"
            )

    def test_stale_session_reloads_current_progress(self):
        session = self.session()
        stale = InterviewSession.objects.get(pk=session.pk)
        Service.record_reply(session, "START")
        Service.record_reply(stale, "First answer")
        self.assertEqual(stale.current_index, 1)
        self.assertEqual(stale.status, "in_progress")

    def test_evaluation_requires_completed_interview(self):
        session = self.session()
        with self.assertRaisesMessage(ValueError, "Complete"):
            Service.evaluate(session)
        self.assertFalse(AnswerEvaluation.objects.exists())

    def test_evaluation_format_and_score_validation(self):
        session = self.session()
        evaluation = AnswerEvaluation(
            session=session, interview_score=70, final_score=74,
            final_recommendation="hold", strengths=["Clarity"], concerns=["Depth"], summary="Needs review",
        )
        evaluation.full_clean()
        text = Service.format_evaluation_for_hr(evaluation)
        for expected in ("Test Candidate", "Backend Engineer", "80/100", "70/100", "74.0/100", "hold", "Clarity", "Depth"):
            self.assertIn(expected, text)
        evaluation.interview_score = 101
        with self.assertRaises(ValidationError):
            evaluation.full_clean()

    def test_latest_rejection_hides_old_questions_and_explains_why(self):
        self.questions()
        rejected = self.screening("reject")
        screening, questions = PipelineService.latest(self.candidate, self.job)
        self.assertEqual(screening.pk, rejected.pk)
        self.assertIsNone(questions)
        reply = WhatsAppService.handle(WhatsAppService.parse(f"get {self.candidate.pk} ; {self.job.pk}"))
        self.assertIn("candidate was rejected at screening", reply)

    def test_actual_flow_routes_all_three_recommendations_without_network(self):
        from core.flows.hr_pipline.flow import HrPipelineFlow

        module = "core.flows.hr_pipline.flow"
        for recommendation in ("proceed", "hold", "reject"):
            with self.subTest(recommendation=recommendation):
                report = {"score": 75, "recommendation": recommendation, "summary": "Test screening"}
                questions = {"technical_questions": ["Explain Python."], "behavioral_questions": [], "follow_up_questions": []}
                screen = SimpleNamespace(kickoff_async=AsyncMock(return_value=SimpleNamespace(raw=json.dumps(report))))
                interview = SimpleNamespace(kickoff_async=AsyncMock(return_value=SimpleNamespace(raw=json.dumps(questions))))
                with patch(f"{module}.ResumeScreeningCrew") as screen_class, patch(f"{module}.InterviewQuestionCrew") as interview_class:
                    screen_class.return_value.crew.return_value = screen
                    interview_class.return_value.crew.return_value = interview
                    flow = HrPipelineFlow()
                    with self.assertNumQueries(0):
                        flow.kickoff()
                    screening, question_set = flow._persist_results(self.candidate, self.job)
                    self.assertEqual(screening.recommendation, recommendation)
                    if recommendation == "reject":
                        interview_class.assert_not_called()
                        self.assertIsNone(question_set)
                        self.assertIsNone(flow.state.final_output["interview_questions"])
                        self.assertFalse(screening.interview_question_sets.exists())
                    else:
                        interview.kickoff_async.assert_awaited_once()
                        self.assertEqual(question_set.screening_result_id, screening.pk)

    def test_bad_screening_does_not_route_to_questions(self):
        from core.flows.hr_pipline.flow import HrPipelineFlow
        flow = HrPipelineFlow()
        for report in ({}, {"error": "Invalid JSON"}, {"recommendation": "unknown"}):
            flow.state.screening_output = report
            with self.subTest(report=report), self.assertRaises(ValueError):
                flow.route_by_recommendation()

    def test_failed_question_generation_saves_no_partial_screening(self):
        from core.flows.hr_pipline.flow import HrPipelineFlow
        flow = HrPipelineFlow()
        flow.state.screening_output = {"score": 75, "recommendation": "hold", "summary": "Test"}
        flow.state.interview_output = {"error": "Bad JSON"}
        with self.assertRaises(ValueError):
            flow._persist_results(self.candidate, self.job)
        self.assertEqual(ScreeningResult.objects.count(), 0)
