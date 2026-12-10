from rest_framework import serializers

from core.models import AnswerEvaluation, Candidate, InterviewAnswer, InterviewSession, JobPosition


class InterviewAnswerSerializer(serializers.ModelSerializer):
    class Meta:
        model = InterviewAnswer
        fields = ["order", "category", "question_text", "answer_text", "answered_at"]
        read_only_fields = fields


class AnswerEvaluationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AnswerEvaluation
        fields = [
            "id", "session", "per_answer", "interview_score", "final_score", "strengths",
            "concerns", "final_recommendation", "summary", "raw_report", "generated_at",
        ]
        read_only_fields = fields


class InterviewSessionSerializer(serializers.ModelSerializer):
    answers = InterviewAnswerSerializer(many=True, read_only=True)
    evaluation = AnswerEvaluationSerializer(read_only=True, allow_null=True)
    total_questions = serializers.IntegerField(read_only=True)

    class Meta:
        model = InterviewSession
        fields = [
            "id", "candidate", "job_position", "question_set", "screening_result", "questions",
            "current_index", "status", "candidate_number", "hr_number", "created_at", "started_at",
            "completed_at", "total_questions", "answers", "evaluation",
        ]
        read_only_fields = fields


class SendInterviewSerializer(serializers.Serializer):
    candidate_id = serializers.PrimaryKeyRelatedField(queryset=Candidate.objects.all(), source="candidate")
    job_position_id = serializers.PrimaryKeyRelatedField(queryset=JobPosition.objects.all(), source="job_position")


class RecordAnswerSerializer(serializers.Serializer):
    text = serializers.CharField(allow_blank=True, max_length=20000)
