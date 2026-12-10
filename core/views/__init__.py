from .department_views import create_department
from .job_position_views import create_job_position
from .candidate_views import create_candidate
from .resume_views import upload_resume
from .screening_result_views import get_screening_result
from .interview_question_set_views import get_interview_question_set
from .whatsapp import TwilioWhatsAppWebhookView
from .interview_views import (
    SendInterviewView, InterviewSessionDetailView, RecordAnswerView, EvaluateInterviewView,
)
