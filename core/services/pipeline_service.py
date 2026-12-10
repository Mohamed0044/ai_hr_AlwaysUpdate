
from core.models import Candidate, JobPosition, ScreeningResult, InterviewQuestionSet




class ResolutionError(ValueError):
    """Raised when we can't resolve a candidate or job reference."""
    pass


class PipelineService:
    @staticmethod
    def resolve_candidate(reference):
        """Resolve a candidate by ID or name."""
        ref = str(reference).strip()

        if not ref:
            raise ResolutionError("Candidate reference is empty.")

        if ref.isdigit():
            try:
                return Candidate.objects.get(pk=int(ref))
            except Candidate.DoesNotExist:
                raise ResolutionError(
                    f"Candidate with ID {ref} does not exist."
                ) from None

        matches = Candidate.objects.filter(full_name__iexact=ref)
        if not matches:
            raise ResolutionError(
                f"No candidate found with name '{ref}'."
            )
        if len(matches) > 1:
            names = ", ".join(f"{c.full_name} (id {c.id})" for c in matches[:5])
            raise ResolutionError(
                f"Multiple candidates found with name '{ref}': {names}"
            )
        return matches[0]

    @staticmethod
    def resolve_job(reference):
        ref = str(reference).strip()
        if not ref:
            raise ResolutionError("Job reference is empty.")
        matches = JobPosition.objects.filter(pk=int(ref)) if ref.isdigit() else (
            JobPosition.objects.filter(title__iexact=ref)
        )
        jobs = list(matches[:2])
        if not jobs:
            raise ResolutionError(f"No job found for '{ref}'.")
        if len(jobs) > 1:
            raise ResolutionError("Multiple jobs have this title. Use the job ID.")
        return jobs[0]

    @staticmethod
    def latest(candidate, job):
        screening = ScreeningResult.objects.filter(
            candidate=candidate, job_position=job
        ).order_by("-generated_at", "-pk").first()
        if screening is None or screening.recommendation == "reject":
            return screening, None
        questions = InterviewQuestionSet.objects.filter(
            candidate=candidate, job_position=job, screening_result=screening
        ).order_by("-generated_at", "-pk").first()
        return screening, questions

    @staticmethod
    def run(candidate: Candidate, job: JobPosition):
        from core.flows.hr_pipline.flow import HrPipelineFlow

        flow = HrPipelineFlow()
        flow.run_pipeline(candidate.pk, job.pk, persist=False)

        return flow._persist_results(candidate, job)
