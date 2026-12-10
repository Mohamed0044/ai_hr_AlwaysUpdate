import copy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from django.db import transaction
from django.test import TestCase, override_settings
from twilio.request_validator import RequestValidator

from core.models import (
    AnswerEvaluation, Candidate, Department, InterviewAnswer,
    InterviewQuestionSet, InterviewSession, JobPosition, ScreeningResult,
)
from core.services import InterviewSessionService as Service
from core.services.whatsapp import WhatsAppService


class InterviewFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        department = Department.objects.create(name="Test engineering")
        cls.job = JobPosition.objects.create(
            department=department, title="Backend Engineer", description="Build reliable APIs",
            required_skills=["Python", "Django"],
        )
        cls.candidate = Candidate.objects.create(
            full_name="Test Candidate", email="interview@example.test", phone="+962791234567"
        )
        cls.screening = ScreeningResult.objects.create(
            candidate=cls.candidate, job_position=cls.job, score=80,
            recommendation="proceed", summary="Screened", raw_report={},
        )
        cls.questions = InterviewQuestionSet.objects.create(
            candidate=cls.candidate, job_position=cls.job, screening_result=cls.screening,
            technical_questions=["Explain transactions."], behavioral_questions=["Describe teamwork."],
        )

    def make_session(self, complete=False):
        session, _ = Service.send_invite(self.candidate, self.job, "whatsapp:+962791234568")
        if complete:
            Service.record_reply(session, "START")
            Service.record_reply(session, "Transactions commit all changes or none.")
            Service.record_reply(session, "I coordinated a code review with teammates.")
        return session

    def report(self):
        return {
            "answers": [
                {"order": 1, "score": 8, "comment": "Explains atomicity."},
                {"order": 2, "score": 6, "comment": "Gives a relevant example."},
            ],
            "interview_score": 70,
            "strengths": ["Atomicity knowledge"], "concerns": ["Limited detail"],
            "recommendation": "hold", "summary": "Adequate knowledge. Needs follow-up.",
        }

    def mock_crew(self, report=None, raw=None):
        mock = patch("core.flows.interview_evaluation.flow.AnswerEvaluationCrew").start()
        self.addCleanup(patch.stopall)
        mock.return_value.crew.return_value.kickoff_async = AsyncMock(
            return_value=SimpleNamespace(raw=raw if raw is not None else json.dumps(report or self.report()))
        )
        return mock


class EvaluationFlowTests(InterviewFixture):
    def test_evaluation_persists_report_scores_and_inputs(self):
        session = self.make_session(complete=True)
        crew = self.mock_crew()
        evaluation = Service.evaluate(session)
        self.assertEqual(session.status, "evaluated")
        self.assertEqual(evaluation.interview_score, 70)
        self.assertEqual(evaluation.final_score, 74)
        self.assertEqual(evaluation.final_recommendation, "hold")
        self.assertEqual(evaluation.raw_report, self.report())
        inputs = crew.return_value.crew.return_value.kickoff_async.call_args.kwargs["inputs"]
        self.assertEqual(set(inputs), {"job_title", "job_description", "required_skills", "screening_report", "qa_pairs"})
        self.assertEqual(json.loads(inputs["screening_report"])["score"], 80)
        self.assertEqual(len(json.loads(inputs["qa_pairs"])), 2)
        with self.assertRaisesMessage(ValueError, "Complete"):
            Service.evaluate(session)
        self.assertEqual(AnswerEvaluation.objects.count(), 1)

    def test_no_screening_uses_interview_score(self):
        session = self.make_session(complete=True)
        session.screening_result = None
        session.save(update_fields=["screening_result"])
        self.mock_crew()
        self.assertEqual(Service.evaluate(session).final_score, 70)

    def test_clamping_rounding_and_unknown_recommendation(self):
        from core.flows.interview_evaluation.flow import InterviewEvaluationFlow
        session = self.make_session(complete=True)
        for score, expected in ((120, 92.0), (-20, 32.0), (71.25, 74.8)):
            with self.subTest(score=score), transaction.atomic():
                flow = InterviewEvaluationFlow()
                flow.state.evaluation_output = {**self.report(), "interview_score": score, "recommendation": "other"}
                evaluation = flow._persist(session)
                self.assertEqual(evaluation.final_score, expected)
                self.assertEqual(evaluation.final_recommendation, "hold")
                transaction.set_rollback(True)

    def test_invalid_json_leaves_completed_session_for_retry(self):
        session = self.make_session(complete=True)
        self.mock_crew(raw="not JSON")
        with self.assertRaisesMessage(ValueError, "valid report"):
            Service.evaluate(session)
        session.refresh_from_db()
        self.assertEqual(session.status, "completed")
        self.assertFalse(AnswerEvaluation.objects.exists())

    def test_malformed_report_is_not_saved(self):
        from core.flows.interview_evaluation.flow import InterviewEvaluationFlow
        session = self.make_session(complete=True)
        mutations = [
            {"interview_score": "nan"}, {"interview_score": True}, {"interview_score": "invalid"},
            {"interview_score": float("inf")}, {"answers": []}, {"strengths": "not a list"},
            {"concerns": [42]}, {"summary": {}},
            {"answers": [{"order": 1, "score": 7, "comment": "OK"}] * 2},
            {"answers": [{"order": 1, "score": 11, "comment": "OK"}, {"order": 2, "score": 5, "comment": "OK"}]},
        ]
        flow = InterviewEvaluationFlow()
        for mutation in mutations:
            flow.state.evaluation_output = {**self.report(), **mutation}
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                flow._persist(session)
        self.assertFalse(AnswerEvaluation.objects.exists())
        session.refresh_from_db()
        self.assertEqual(session.status, "completed")

    def test_incomplete_answers_are_not_sent_to_ai(self):
        session = self.make_session(complete=True)
        session.answers.first().delete()
        crew = self.mock_crew()
        with self.assertRaisesMessage(ValueError, "every question"):
            Service.evaluate(session)
        crew.assert_not_called()

    def test_session_save_failure_rolls_back_evaluation(self):
        from core.flows.interview_evaluation.flow import InterviewEvaluationFlow
        session = self.make_session(complete=True)
        flow = InterviewEvaluationFlow()
        flow.state.evaluation_output = self.report()
        with patch.object(InterviewSession, "save", side_effect=RuntimeError("Save failed")):
            with self.assertRaises(RuntimeError):
                flow._persist(session)
        self.assertFalse(AnswerEvaluation.objects.exists())
        session.refresh_from_db()
        self.assertEqual(session.status, "completed")

    def test_persist_returns_existing_evaluation_on_competing_finish(self):
        from core.flows.interview_evaluation.flow import InterviewEvaluationFlow
        session = self.make_session(complete=True)
        flow = InterviewEvaluationFlow()
        flow.state.evaluation_output = self.report()
        first = flow._persist(session)
        second = flow._persist(session)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(AnswerEvaluation.objects.count(), 1)

    def test_real_crew_configuration_and_placeholders(self):
        from core.crews import AnswerEvaluationCrew
        crew = AnswerEvaluationCrew().crew()
        self.assertEqual(len(crew.agents), 1)
        self.assertEqual(len(crew.tasks), 1)
        inputs = {name: "test input" for name in (
            "job_title", "job_description", "required_skills", "screening_report", "qa_pairs"
        )}
        crew.tasks[0].interpolate_inputs_and_add_conversation_history(inputs)
        for name in inputs:
            self.assertNotIn("{" + name + "}", crew.tasks[0].description)


@override_settings(TWILIO_ACCOUNT_SID="", TWILIO_AUTH_TOKEN="", TWILIO_WHATSAPP_FROM="")
class InterviewAPITests(InterviewFixture):
    def send(self):
        return self.client.post("/api/interviews/send/", {
            "candidate_id": self.candidate.pk, "job_position_id": self.job.pk
        }, content_type="application/json")

    def test_whole_rest_journey_without_twilio(self):
        self.mock_crew()
        with patch.object(WhatsAppService, "send") as send:
            response = self.send()
            self.assertEqual(response.status_code, 201, response.content)
            data = response.json()
            self.assertIn("invite_text", data)
            self.assertIn("warning", data)
            self.assertIsNone(data["session"]["evaluation"])
            session_id = data["session"]["id"]
            answer_url = f"/api/interviews/{session_id}/answer/"
            for text in ("START", "", "Atomic writes", "Code reviews"):
                response = self.client.post(answer_url, {"text": text}, content_type="application/json")
                self.assertEqual(response.status_code, 200, response.content)
            self.assertTrue(response.json()["finished"])
            response = self.client.post(f"/api/interviews/{session_id}/evaluate/")
            self.assertEqual(response.status_code, 201, response.content)
            response = self.client.get(f"/api/interviews/{session_id}/")
            data = response.json()
            self.assertEqual(data["status"], "evaluated")
            self.assertEqual(len(data["answers"]), 2)
            self.assertEqual(data["evaluation"]["final_score"], 74)
            send.assert_not_called()

    def test_delivery_failure_keeps_session(self):
        with patch.object(WhatsAppService, "can_send", return_value=True), patch.object(WhatsAppService, "send", side_effect=RuntimeError("Failed")):
            with self.assertLogs("core.views.interview_views", level="ERROR"):
                response = self.send()
        self.assertEqual(response.status_code, 201)
        self.assertIn("Invite not delivered", response.json()["warning"])
        self.assertEqual(InterviewSession.objects.count(), 1)

    def test_bad_inputs_and_missing_sessions(self):
        for payload in ({}, {"candidate_id": "no", "job_position_id": self.job.pk}, {"candidate_id": 999999, "job_position_id": self.job.pk}):
            response = self.client.post("/api/interviews/send/", payload, content_type="application/json")
            self.assertEqual(response.status_code, 400)
        for suffix in ("", "answer/", "evaluate/"):
            method = self.client.get if not suffix else self.client.post
            self.assertEqual(method(f"/api/interviews/999999/{suffix}").status_code, 404)
        session = self.make_session()
        self.assertEqual(self.client.post(f"/api/interviews/{session.pk}/answer/", {}, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(f"/api/interviews/{session.pk}/evaluate/").status_code, 400)
        self.assertEqual(self.client.get("/api/interviews/send/").status_code, 405)

    def test_rejection_duplicate_and_unexpected_failure(self):
        self.make_session()
        self.assertEqual(self.send().status_code, 400)
        with patch.object(Service, "send_invite", side_effect=RuntimeError("secret internal details")):
            with self.assertLogs("core.views.interview_views", level="ERROR"):
                response = self.send()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret internal details", response.content.decode())


@override_settings(
    TWILIO_ACCOUNT_SID="ACtest", TWILIO_AUTH_TOKEN="test-token",
    TWILIO_WHATSAPP_FROM="whatsapp:+15555555555", TWILIO_WEBHOOK_URL="",
)
class InterviewWhatsAppTests(InterviewFixture):
    def webhook(self, text, sender="whatsapp:+962791234567", **headers):
        url = "/api/whatsapp/webhook/"
        data = {"Body": text, "From": sender}
        signature = RequestValidator("test-token").compute_signature("http://testserver" + url, data)
        return self.client.post(url, data, HTTP_X_TWILIO_SIGNATURE=signature, **headers)

    def test_send_command_carries_hr_number(self):
        parsed = WhatsAppService.parse(f"send {self.candidate.pk} ; {self.job.pk}")
        self.assertEqual(parsed.action, "send")
        with patch.object(WhatsAppService, "send") as send:
            reply = WhatsAppService.handle(parsed, from_number="whatsapp:+962791234568")
        session = InterviewSession.objects.get()
        self.assertEqual(session.hr_number, "whatsapp:+962791234568")
        self.assertEqual(send.call_args.args[0], "whatsapp:+962791234567")
        self.assertIn("Interview sent", reply)

    def test_no_twilio_and_same_phone_do_not_create_session(self):
        parsed = WhatsAppService.parse(f"send {self.candidate.pk} ; {self.job.pk}")
        with patch.object(WhatsAppService, "can_send", return_value=False):
            self.assertIn("not configured", WhatsAppService.handle(parsed))
        self.assertIn("different phone", WhatsAppService.handle(parsed, from_number=self.candidate.phone))
        self.assertFalse(InterviewSession.objects.exists())

    def test_candidate_answers_never_run_hr_commands(self):
        session = self.make_session()
        with patch.object(WhatsAppService, "handle") as handle, patch("core.views.whatsapp.threading.Thread") as thread:
            self.assertIn("Question 1", self.webhook("START").content.decode())
            response = self.webhook("run 1 ; 2")
            self.assertIn("Question 2", response.content.decode())
            response = self.webhook("My final answer")
            self.assertIn("Thank you", response.content.decode())
            handle.assert_not_called()
            thread.assert_called_once()
            self.assertEqual(thread.call_args.kwargs["args"], (session.pk,))
            thread.return_value.start.assert_called_once()
        self.assertEqual(session.answers.first().answer_text, "run 1 ; 2")

    def test_hr_fast_and_slow_paths_pass_sender(self):
        sender = "whatsapp:+962791234568"
        with patch.object(WhatsAppService, "handle", return_value="help text") as handle:
            response = self.webhook("help", sender)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(handle.call_args.kwargs["from_number"], sender)
        with patch("core.views.whatsapp.threading.Thread") as thread:
            response = self.webhook("run 1 ; 2", sender)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(thread.call_args.kwargs["args"][0], sender)

    def test_background_evaluation_sends_only_to_hr(self):
        from core.views.whatsapp import run_evaluation_in_background
        session = self.make_session(complete=True)
        self.mock_crew()
        with patch.object(WhatsAppService, "send") as send, patch("core.views.whatsapp.close_old_connections") as close:
            run_evaluation_in_background(session.pk)
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0], session.hr_number)
        self.assertIn("Final score: 74.0", send.call_args.args[1])
        self.assertEqual(close.call_count, 2)

    def test_background_failures_are_reported_and_connections_closed(self):
        from core.views.whatsapp import run_evaluation_in_background
        session = self.make_session(complete=True)
        with patch.object(Service, "evaluate", side_effect=RuntimeError("AI unavailable")), patch.object(WhatsAppService, "send") as send, patch("core.views.whatsapp.close_old_connections") as close:
            with self.assertLogs("core.views.whatsapp", level="ERROR"):
                run_evaluation_in_background(session.pk)
        self.assertEqual(send.call_args.args[0], session.hr_number)
        self.assertIn("Evaluation failed", send.call_args.args[1])
        self.assertEqual(close.call_count, 2)

    def test_notification_failure_does_not_claim_saved_evaluation_failed(self):
        from core.views.whatsapp import run_evaluation_in_background
        session = self.make_session(complete=True)
        self.mock_crew()
        with patch.object(WhatsAppService, "send", side_effect=RuntimeError("Delivery failed")) as send, patch("core.views.whatsapp.close_old_connections"):
            with self.assertLogs("core.views.whatsapp", level="ERROR"):
                run_evaluation_in_background(session.pk)
        self.assertEqual(send.call_count, 1)
        session.refresh_from_db()
        self.assertEqual(session.status, "evaluated")

    def test_long_outbound_messages_wait_between_chunks(self):
        with patch("twilio.rest.Client") as client, patch("core.services.whatsapp.time.sleep") as sleep:
            WhatsAppService.send(self.candidate.phone, "x" * 3001)
        messages = client.return_value.messages.create.call_args_list
        self.assertEqual([len(call.kwargs["body"]) for call in messages], [1500, 1500, 1])
        self.assertEqual(sleep.call_count, 2)
        sleep.assert_called_with(3)

    def test_forged_webhook_is_rejected_before_processing(self):
        with patch.object(WhatsAppService, "handle") as handle:
            response = self.client.post("/api/whatsapp/webhook/", {"Body": "run 1 ; 2", "From": self.candidate.phone})
        self.assertEqual(response.status_code, 403)
        handle.assert_not_called()

    def test_public_webhook_url_validates_signature(self):
        public = "https://example.ngrok-free.app/api/whatsapp/webhook/"
        data = {"Body": "help", "From": "whatsapp:+962791234568"}
        signature = RequestValidator("test-token").compute_signature(public, data)
        with override_settings(TWILIO_WEBHOOK_URL=public):
            response = self.client.post("/api/whatsapp/webhook/", data, HTTP_X_TWILIO_SIGNATURE=signature)
        self.assertEqual(response.status_code, 200)
