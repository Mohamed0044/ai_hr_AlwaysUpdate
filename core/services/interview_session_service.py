import re

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.models import (
    Candidate, InterviewAnswer, InterviewQuestionSet, InterviewSession, ScreeningResult,
)


class InterviewSessionService:
    ACTIVE_STATUSES = (InterviewSession.Status.INVITED, InterviewSession.Status.IN_PROGRESS)

    @staticmethod
    def normalize_phone(raw: str) -> str:
        number = re.sub(r"^whatsapp:", "", (raw or "").strip(), flags=re.IGNORECASE)
        number = re.sub(r"[\s-]", "", number)
        if not number:
            raise ValueError("Candidate has no phone number.")
        if not number.startswith("+"):
            number = "+" + number
        if not re.fullmatch(r"\+[1-9][0-9]{6,14}", number):
            raise ValueError("Use an international phone number, for example +962791234567.")
        return number

    @staticmethod
    def send_invite(candidate, job_position, hr_number: str = ""):
        try:
            with transaction.atomic():
                candidate = Candidate.objects.select_for_update().get(pk=candidate.pk)
                screening = ScreeningResult.objects.filter(
                    candidate=candidate, job_position=job_position
                ).order_by("-generated_at", "-pk").first()
                if screening is None:
                    raise ValueError("Run screening first.")
                if screening.recommendation == ScreeningResult.Recommendation.REJECT:
                    raise ValueError("Candidate was rejected at screening and cannot be interviewed.")
                question_set = InterviewQuestionSet.objects.filter(
                    candidate=candidate, job_position=job_position, screening_result=screening
                ).order_by("-generated_at", "-pk").first()
                if question_set is None:
                    raise ValueError("No interview questions for the latest screening. Generate questions first.")
                number = InterviewSessionService.normalize_phone(candidate.phone)
                if hr_number and number == InterviewSessionService.normalize_phone(hr_number):
                    raise ValueError("HR and the candidate must use different phone numbers.")
                active = InterviewSession.objects.filter(
                    status__in=InterviewSessionService.ACTIVE_STATUSES
                )
                if active.filter(candidate=candidate).exists():
                    raise ValueError("This candidate already has an active interview.")
                if active.filter(candidate_number=number).exists():
                    raise ValueError("This phone number already has an active interview.")
                questions = []
                for category, field in (
                    ("technical", "technical_questions"),
                    ("behavioral", "behavioral_questions"),
                    ("follow_up", "follow_up_questions"),
                ):
                    items = getattr(question_set, field)
                    if not isinstance(items, list) or any(
                        not isinstance(item, str) or not item.strip() for item in items
                    ):
                        raise ValueError("Interview questions must be lists of non-empty text.")
                    questions.extend({"category": category, "text": item.strip()} for item in items)
                if not questions:
                    raise ValueError("The interview question set is empty.")
                session = InterviewSession(
                    candidate=candidate, job_position=job_position,
                    question_set=question_set, screening_result=screening,
                    questions=questions, candidate_number=number, hr_number=hr_number,
                )
                session.full_clean()
                session.save()
        except IntegrityError as exc:
            raise ValueError("An active interview already exists for this candidate or phone.") from exc
        invite = (
            f"Hi {candidate.full_name}, you've been invited to a short written interview "
            f"for {job_position.title} ({session.total_questions} questions). "
            "Reply START when you're ready."
        )
        return session, invite

    @staticmethod
    def find_active_session(from_number: str):
        try:
            number = InterviewSessionService.normalize_phone(from_number)
        except ValueError:
            return None
        return InterviewSession.objects.filter(
            candidate_number=number, status__in=InterviewSessionService.ACTIVE_STATUSES
        ).order_by("-created_at", "-pk").first()

    @staticmethod
    def record_reply(session, text: str) -> dict:
        if not isinstance(text, str):
            raise ValueError("The answer must be text.")
        text = text.strip()
        with transaction.atomic():
            current = InterviewSession.objects.select_for_update().get(pk=session.pk)
            if current.status == InterviewSession.Status.INVITED:
                if text.lower() != "start":
                    result = {"reply": "Reply START when you're ready.", "finished": False}
                else:
                    current.status = InterviewSession.Status.IN_PROGRESS
                    current.started_at = timezone.now()
                    current.save(update_fields=["status", "started_at"])
                    result = {"reply": InterviewSessionService.format_question(current), "finished": False}
            elif current.status == InterviewSession.Status.IN_PROGRESS:
                if not text:
                    result = {"reply": InterviewSessionService.format_question(current), "finished": False}
                else:
                    if not 0 <= current.current_index < current.total_questions:
                        raise ValueError("The interview question index is invalid.")
                    question = current.questions[current.current_index]
                    InterviewAnswer.objects.create(
                        session=current, order=current.current_index + 1,
                        category=question["category"], question_text=question["text"],
                        answer_text=text,
                    )
                    current.current_index += 1
                    finished = current.current_index == current.total_questions
                    if finished:
                        current.status = InterviewSession.Status.COMPLETED
                        current.completed_at = timezone.now()
                    current.save(update_fields=["current_index", "status", "completed_at"])
                    result = {
                        "reply": (
                            "Thank you, that's everything. HR will be in touch."
                            if finished else InterviewSessionService.format_question(current)
                        ),
                        "finished": finished,
                    }
            else:
                raise ValueError("This interview is no longer accepting answers.")
        session.refresh_from_db()
        return result

    @staticmethod
    def evaluate(session):
        session.refresh_from_db()
        if session.status != InterviewSession.Status.COMPLETED:
            raise ValueError("Complete the interview before evaluating it.")
        from core.flows.interview_evaluation.flow import InterviewEvaluationFlow

        InterviewEvaluationFlow().kickoff(session_id=session.pk)
        session.refresh_from_db()
        return session.evaluation

    @staticmethod
    def format_question(session) -> str:
        if not 0 <= session.current_index < session.total_questions:
            raise ValueError("No pending question in this interview.")
        question = session.questions[session.current_index]
        return (
            f"Question {session.current_index + 1} of {session.total_questions} "
            f"({question['category']}):\n{question['text']}"
        )

    @staticmethod
    def format_evaluation_for_hr(evaluation) -> str:
        session = evaluation.session
        screening_score = (
            f"{session.screening_result.score}/100" if session.screening_result_id else "N/A"
        )
        strengths = ", ".join(evaluation.strengths) or "None listed"
        concerns = ", ".join(evaluation.concerns) or "None listed"
        return (
            f"Interview evaluation: {session.candidate.full_name} / {session.job_position.title}\n"
            f"Screening score: {screening_score}\n"
            f"Interview score: {evaluation.interview_score:g}/100\n"
            f"Final score: {evaluation.final_score:.1f}/100\n"
            f"Recommendation: {evaluation.final_recommendation}\n"
            f"Strengths: {strengths}\nConcerns: {concerns}\n"
            f"Summary: {evaluation.summary or 'None'}"
        )
