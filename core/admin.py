from django.contrib import admin

# Register your models here.


from .models import (
    Department,
    JobPosition,
    Candidate,
    Resume,
    ScreeningResult,
    InterviewQuestionSet,
    InterviewSession,
    InterviewAnswer,
    AnswerEvaluation,
)


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'created_at')
    search_fields = ('name',)
    readonly_fields = ('created_at',)


@admin.register(JobPosition)
class JobPositionAdmin(admin.ModelAdmin):
    list_display = ('title', 'department', 'created_at')
    search_fields = ('title', 'department__name')
    list_filter = ('department',)
    readonly_fields = ('created_at',)


@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'email', 'phone', 'created_at')
    search_fields = ('full_name', 'email', 'phone')
    readonly_fields = ('created_at',)


@admin.register(Resume)
class ResumeAdmin(admin.ModelAdmin):
    list_display = ('candidate', 'file', 'uploaded_at')
    search_fields = ('candidate__full_name', 'candidate__email')
    readonly_fields = ('uploaded_at',)


@admin.register(ScreeningResult)
class ScreeningResultAdmin(admin.ModelAdmin):
    list_display = (
        'candidate', 'job_position', 'score',
        'recommendation', 'generated_at',
    )
    search_fields = ('candidate__full_name', 'job_position__title')
    list_filter = ('recommendation', 'job_position')
    readonly_fields = ('generated_at',)


@admin.register(InterviewQuestionSet)
class InterviewQuestionSetAdmin(admin.ModelAdmin):
    list_display = ('candidate', 'job_position', 'generated_at')
    search_fields = ('candidate__full_name', 'job_position__title')
    list_filter = ('job_position',)
    readonly_fields = ('generated_at',)


@admin.register(InterviewSession)
class InterviewSessionAdmin(admin.ModelAdmin):
    list_display = ('candidate', 'job_position', 'status', 'current_index', 'total_questions', 'created_at')
    search_fields = ('candidate__full_name', 'candidate_number', 'job_position__title')
    list_filter = ('status', 'job_position')
    readonly_fields = ('created_at',)


@admin.register(InterviewAnswer)
class InterviewAnswerAdmin(admin.ModelAdmin):
    list_display = ('session', 'order', 'category', 'answered_at')
    search_fields = ('session__candidate__full_name', 'question_text', 'answer_text')
    list_filter = ('category',)
    readonly_fields = ('answered_at',)


@admin.register(AnswerEvaluation)
class AnswerEvaluationAdmin(admin.ModelAdmin):
    list_display = ('session', 'interview_score', 'final_score', 'final_recommendation', 'generated_at')
    search_fields = ('session__candidate__full_name', 'session__job_position__title')
    list_filter = ('final_recommendation',)
    readonly_fields = ('generated_at',)
