from django.core.validators import MinValueValidator
from django.db import models


class InterviewAnswer(models.Model):
    session = models.ForeignKey(
        "InterviewSession", on_delete=models.CASCADE, related_name="answers"
    )
    order = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    category = models.CharField(
        max_length=20,
        choices=[("technical", "Technical"), ("behavioral", "Behavioral"), ("follow_up", "Follow-up")],
    )
    question_text = models.TextField()
    answer_text = models.TextField()
    answered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "interview_answers"
        ordering = ["order"]
        unique_together = [("session", "order")]

    def __str__(self):
        return f"Session {self.session_id}, answer {self.order}"
