from django.core.exceptions import ValidationError
from django.db import models


class InterviewSession(models.Model):
    class Status(models.TextChoices):
        INVITED = "invited", "Invited"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        EVALUATED = "evaluated", "Evaluated"
        CANCELLED = "cancelled", "Cancelled"

    candidate = models.ForeignKey(
        "Candidate", on_delete=models.PROTECT, related_name="interview_sessions"
    )
    job_position = models.ForeignKey(
        "JobPosition", on_delete=models.PROTECT, related_name="interview_sessions"
    )
    question_set = models.ForeignKey(
        "InterviewQuestionSet", on_delete=models.PROTECT, related_name="interview_sessions"
    )
    screening_result = models.ForeignKey(
        "ScreeningResult", on_delete=models.PROTECT, null=True, blank=True,
        related_name="interview_sessions",
    )
    questions = models.JSONField(default=list)
    current_index = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.INVITED)
    candidate_number = models.CharField(max_length=30)
    hr_number = models.CharField(max_length=30, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "interview_sessions"
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["candidate"], condition=models.Q(status__in=["invited", "in_progress"]),
                name="one_active_interview_candidate",
            ),
            models.UniqueConstraint(
                fields=["candidate_number"], condition=models.Q(status__in=["invited", "in_progress"]),
                name="one_active_interview_phone",
            ),
        ]

    @property
    def total_questions(self):
        return len(self.questions)

    def __str__(self):
        return f"{self.candidate} / {self.job_position} ({self.status})"

    def clean(self):
        super().clean()
        if not isinstance(self.questions, list) or not self.questions:
            raise ValidationError({"questions": "At least one question is required."})
        for question in self.questions:
            if (
                not isinstance(question, dict)
                or question.get("category") not in ("technical", "behavioral", "follow_up")
                or not isinstance(question.get("text"), str)
                or not question["text"].strip()
            ):
                raise ValidationError({"questions": "Each question needs a category and non-empty text."})
        if self.current_index > self.total_questions:
            raise ValidationError({"current_index": "Question index exceeds the question count."})
        if self.question_set_id:
            question_set = self.question_set
            if (question_set.candidate_id, question_set.job_position_id) != (
                self.candidate_id, self.job_position_id
            ):
                raise ValidationError({"question_set": "Questions must match the candidate and job."})
            if self.screening_result_id and question_set.screening_result_id != self.screening_result_id:
                raise ValidationError({"screening_result": "Screening must match the question set."})
