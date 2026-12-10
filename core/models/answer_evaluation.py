from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class AnswerEvaluation(models.Model):
    class Recommendation(models.TextChoices):
        HIRE = "hire", "Hire"
        HOLD = "hold", "Hold"
        REJECT = "reject", "Reject"

    session = models.OneToOneField(
        "InterviewSession", on_delete=models.CASCADE, related_name="evaluation"
    )
    per_answer = models.JSONField(default=list, blank=True)
    interview_score = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(100)])
    final_score = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(100)])
    strengths = models.JSONField(default=list, blank=True)
    concerns = models.JSONField(default=list, blank=True)
    final_recommendation = models.CharField(max_length=10, choices=Recommendation.choices)
    summary = models.TextField(blank=True)
    raw_report = models.JSONField(default=dict, blank=True)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "answer_evaluations"
        ordering = ["-generated_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(interview_score__gte=0, interview_score__lte=100),
                name="evaluation_interview_score_range",
            ),
            models.CheckConstraint(
                condition=models.Q(final_score__gte=0, final_score__lte=100),
                name="evaluation_final_score_range",
            ),
        ]

    def __str__(self):
        return f"Session {self.session_id}: {self.final_score}/100 ({self.final_recommendation})"
