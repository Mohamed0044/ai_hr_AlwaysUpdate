import json
import logging
import math

from crewai.flow import Flow, start
from django.db import transaction

from core.crews import AnswerEvaluationCrew
from core.models import AnswerEvaluation, InterviewSession
from core.utils import parse_json_output
from .schema import InterviewEvaluationState

logger = logging.getLogger(__name__)


class InterviewEvaluationFlow(Flow[InterviewEvaluationState]):
    @start()
    async def evaluate_answers(self):
        result = await AnswerEvaluationCrew().crew().kickoff_async(
            inputs={
                "job_title": self.state.job_title,
                "job_description": self.state.job_description,
                "required_skills": self.state.required_skills,
                "screening_report": self.state.screening_report,
                "qa_pairs": self.state.qa_pairs,
            }
        )
        try:
            self.state.evaluation_output = parse_json_output(result.raw)
        except (ValueError, TypeError):
            logger.warning("Answer evaluator returned invalid JSON for session %s", self.state.session_id)
            self.state.evaluation_output = {"error": "Invalid answer evaluation JSON."}
        return self.state.evaluation_output

    def kickoff(self, session_id):
        session = InterviewSession.objects.select_related(
            "job_position", "screening_result"
        ).get(pk=session_id)
        if session.status != InterviewSession.Status.COMPLETED:
            raise ValueError("Complete the interview before evaluating it.")
        answers = list(session.answers.all())
        if (
            not answers
            or [answer.order for answer in answers] != list(range(1, session.total_questions + 1))
            or session.current_index != session.total_questions
        ):
            raise ValueError("The interview does not have an answer for every question.")
        screening = session.screening_result
        report = dict(screening.raw_report or {}) if screening else {}
        if screening:
            report.update(
                score=screening.score, recommendation=screening.recommendation,
                strengths=screening.strengths, missing_skills=screening.missing_skills,
                summary=screening.summary,
            )
        self.state.session_id = session.pk
        self.state.job_title = session.job_position.title
        self.state.job_description = session.job_position.description
        self.state.required_skills = json.dumps(session.job_position.required_skills, ensure_ascii=False)
        self.state.screening_report = json.dumps(report, ensure_ascii=False)
        self.state.qa_pairs = json.dumps([
            {"order": answer.order, "category": answer.category,
             "question": answer.question_text, "answer": answer.answer_text}
            for answer in answers
        ], ensure_ascii=False)
        self.state.evaluation_output = {}
        super().kickoff()
        return self._persist(session)

    @staticmethod
    def _number(value, field):
        if isinstance(value, bool):
            raise ValueError(f"Invalid {field} in the evaluation.")
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"Invalid {field} in the evaluation.") from exc
        if not math.isfinite(number):
            raise ValueError(f"Invalid {field} in the evaluation.")
        return number

    def _persist(self, session):
        report = self.state.evaluation_output
        required = {"answers", "interview_score", "strengths", "concerns", "recommendation", "summary"}
        if not isinstance(report, dict) or "error" in report or not required.issubset(report):
            raise ValueError("The evaluator did not return a complete valid report. Please retry evaluation.")
        score = max(0.0, min(100.0, self._number(report["interview_score"], "interview_score")))
        per_answer = report["answers"]
        if not isinstance(per_answer, list) or len(per_answer) != session.total_questions:
            raise ValueError("The evaluation must score every answer exactly once.")
        cleaned_answers = []
        for order, item in enumerate(per_answer, 1):
            if (
                not isinstance(item, dict) or type(item.get("order")) is not int
                or item["order"] != order or not isinstance(item.get("comment"), str)
                or not item["comment"].strip()
            ):
                raise ValueError("Invalid answer order or comment in the evaluation.")
            answer_score = self._number(item.get("score"), "answer score")
            if not 0 <= answer_score <= 10:
                raise ValueError("Each answer score must be between 0 and 10.")
            cleaned_answers.append({"order": order, "score": answer_score, "comment": item["comment"]})
        for field in ("strengths", "concerns"):
            if not isinstance(report[field], list) or any(not isinstance(item, str) for item in report[field]):
                raise ValueError(f"Evaluation {field} must be a list of text.")
        if not isinstance(report["summary"], str):
            raise ValueError("Evaluation summary must be text.")
        recommendation = report["recommendation"]
        if recommendation not in AnswerEvaluation.Recommendation.values:
            recommendation = AnswerEvaluation.Recommendation.HOLD
        with transaction.atomic():
            current = InterviewSession.objects.select_for_update().get(pk=session.pk)
            existing = AnswerEvaluation.objects.filter(session=current).first()
            if existing is not None:
                return existing
            if current.status != InterviewSession.Status.COMPLETED:
                raise ValueError("Complete the interview before evaluating it.")
            screening_score = current.screening_result.score if current.screening_result_id else None
            final_score = round(0.4 * screening_score + 0.6 * score if screening_score is not None else score, 1)
            evaluation = AnswerEvaluation(
                session=current, per_answer=cleaned_answers, interview_score=score,
                final_score=final_score, strengths=report["strengths"], concerns=report["concerns"],
                final_recommendation=recommendation, summary=report["summary"], raw_report=report,
            )
            evaluation.full_clean()
            evaluation.save()
            current.status = InterviewSession.Status.EVALUATED
            current.save(update_fields=["status"])
        return evaluation
