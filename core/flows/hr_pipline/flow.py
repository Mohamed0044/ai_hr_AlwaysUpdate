import json
from core.models import Candidate, JobPosition, Resume
from core.services.resume_parser import ResumeParser
from crewai.flow import Flow, listen, or_, router, start
from django.db import transaction
from core.models import ScreeningResult, InterviewQuestionSet
from core.crews import ResumeScreeningCrew, InterviewQuestionCrew
from core.utils import parse_json_output
from .schema import HRPipelineState


class HrPipelineFlow(Flow[HRPipelineState]):

    @start()
    async def screen_resume(self):
        result = await ResumeScreeningCrew().crew().kickoff_async(
            inputs={
                "candidate_resume": self.state.candidate_resume,
                "job_title": self.state.job_title,
                "job_description": self.state.job_description,
                "required_skills": self.state.required_skills,
            }
        )

        try:
            self.state.screening_output = parse_json_output(result.raw)
        except ValueError:
            self.state.screening_output = {"error": "Invalid screening JSON"}

        return self.state.screening_output

    @router(screen_resume)
    def route_by_recommendation(self):
        report = self.state.screening_output
        if not report or "error" in report:
            raise ValueError("Cannot continue with an invalid screening report.")
        recommendation = report.get("recommendation")
        if recommendation not in ScreeningResult.Recommendation.values:
            raise ValueError("Invalid screening recommendation.")
        return recommendation

    @listen("reject")
    def handle_reject(self):
        self.state.interview_output = None
        self.state.final_output = {
            "screening_report": self.state.screening_output,
            "interview_questions": None,
        }
        return self.state.final_output

    @listen(or_("proceed", "hold"))
    async def generate_questions(self):
        if "error" in self.state.screening_output:
            return self.state.screening_output

        result = await InterviewQuestionCrew().crew().kickoff_async(
            inputs={
                "candidate_resume": self.state.candidate_resume,
                "job_title": self.state.job_title,
                "job_description": self.state.job_description,
                "screening_report": json.dumps(self.state.screening_output),
            }
        )

        try:
            self.state.interview_output = parse_json_output(result.raw)
        except ValueError:
            self.state.interview_output = {"error": "Invalid interview JSON"}

        return self.state.interview_output

    @listen(generate_questions)
    def combine_results(self):
        self.state.final_output = {
            "screening_report": self.state.screening_output,
            "interview_questions": self.state.interview_output,
        }
        return self.state.final_output



    @staticmethod
    def _load_input_from_db(candidate_id, job_position_id):
        candidate = Candidate.objects.get(pk=candidate_id)
        job_position = JobPosition.objects.get(pk=job_position_id)

        resume = (
            Resume.objects.filter(candidate=candidate)
            .order_by("-uploaded_at")
            .first()
        )

        if resume is None:
            raise ValueError(
                f"Candidate {candidate.full_name} has no uploaded resume."
            )

        resume_text = ResumeParser.extract_text(resume.file)

        if not resume_text or not resume_text.strip():
            raise ValueError(
                f"Uploaded resume of {candidate.full_name} appears empty."
            )

        return candidate, resume_text, job_position

    def _persist_results(self, candidate, job_position):
        report = self.state.screening_output
        questions = self.state.interview_output

        if not report or "error" in report:
            raise ValueError("Cannot save an invalid screening report.")

        if report.get("recommendation") == ScreeningResult.Recommendation.REJECT:
            questions = None
        elif not questions or "error" in questions:
            raise ValueError("Cannot save invalid interview questions.")

        with transaction.atomic():
            screening = ScreeningResult(
                candidate=candidate,
                job_position=job_position,
                score=report.get("score"),
                strengths=report.get("strengths", []),
                missing_skills=report.get("missing_skills", []),
                recommendation=report.get("recommendation"),
                summary=report.get("summary", ""),
                raw_report=report,
            )
            screening.full_clean()
            screening.save()

            if questions is None:
                return screening, None

            question_set = InterviewQuestionSet(
                candidate=candidate,
                job_position=job_position,
                screening_result=screening,
                technical_questions=questions.get(
                    "technical_questions", []
                ),
                behavioral_questions=questions.get(
                    "behavioral_questions", []
                ),
                follow_up_questions=questions.get(
                    "follow_up_questions", []
                ),
            )
            question_set.full_clean()
            question_set.save()

        return screening, question_set
    def run_pipeline(
        self,
        candidate_id,
        job_position_id,
        persist=True,
    ):
        try:
            candidate, resume_text, job_position = (
                self._load_input_from_db(
                    candidate_id,
                    job_position_id,
                )
            )
        except Candidate.DoesNotExist:
            raise ValueError("Candidate was not found.") from None
        except JobPosition.DoesNotExist:
            raise ValueError("Job position was not found.") from None

        result = self.kickoff(
            inputs={
                "candidate_id": candidate.id,
                "job_position_id": job_position.id,
                "candidate_resume": resume_text,
                "job_title": job_position.title,
                "job_description": job_position.description,
                "required_skills": ", ".join(
                    job_position.required_skills or []
                ),
                "screening_output": {},
                "interview_output": None,
                "final_output": {},
            }
        )

        if persist:
            self._persist_results(candidate, job_position)

        return result
