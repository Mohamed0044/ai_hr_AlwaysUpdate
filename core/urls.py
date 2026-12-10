from django.urls import path
from .views.whatsapp import TwilioWhatsAppWebhookView
from .views import (
    create_department,
    create_job_position,
    create_candidate,
    upload_resume,
    get_screening_result,
    get_interview_question_set,
    SendInterviewView,
    InterviewSessionDetailView,
    RecordAnswerView,
    EvaluateInterviewView,
)


urlpatterns = [
    path('interviews/send/', SendInterviewView.as_view(), name='send_interview'),
    path('interviews/<int:pk>/', InterviewSessionDetailView.as_view(), name='interview_session_detail'),
    path('interviews/<int:pk>/answer/', RecordAnswerView.as_view(), name='record_interview_answer'),
    path('interviews/<int:pk>/evaluate/', EvaluateInterviewView.as_view(), name='evaluate_interview'),
    path(
        'departments/',
        create_department,
        name='create_department',
    ),
    path(
        'job-positions/',
        create_job_position,
        name='create_job_position',
    ),
    path(
        'candidates/',
        create_candidate,
        name='create_candidate',
    ),
    path(
        'resumes/',
        upload_resume,
        name='upload_resume',
    ),
    path(
        'screening-results/<int:pk>/',
        get_screening_result,
        name='screening_result_detail',
    ),
    path(
        'interview-question-sets/<int:pk>/',
        get_interview_question_set,
        name='interview_question_set_detail',
    ),



    path(
            'whatsapp/webhook/',
            TwilioWhatsAppWebhookView.as_view(),
            name='whatsapp-webhook',
        ),

]
