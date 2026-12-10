
import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='InterviewSession',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('questions', models.JSONField(default=list)),
                ('current_index', models.PositiveIntegerField(default=0)),
                ('status', models.CharField(choices=[('invited', 'Invited'), ('in_progress', 'In progress'), ('completed', 'Completed'), ('evaluated', 'Evaluated'), ('cancelled', 'Cancelled')], default='invited', max_length=20)),
                ('candidate_number', models.CharField(max_length=30)),
                ('hr_number', models.CharField(blank=True, max_length=30)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('started_at', models.DateTimeField(blank=True, null=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('candidate', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='interview_sessions', to='core.candidate')),
                ('job_position', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='interview_sessions', to='core.jobposition')),
                ('question_set', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='interview_sessions', to='core.interviewquestionset')),
                ('screening_result', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='interview_sessions', to='core.screeningresult')),
            ],
            options={
                'db_table': 'interview_sessions',
                'ordering': ['-created_at', '-pk'],
            },
        ),
        migrations.CreateModel(
            name='InterviewAnswer',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('order', models.PositiveIntegerField(validators=[django.core.validators.MinValueValidator(1)])),
                ('category', models.CharField(choices=[('technical', 'Technical'), ('behavioral', 'Behavioral'), ('follow_up', 'Follow-up')], max_length=20)),
                ('question_text', models.TextField()),
                ('answer_text', models.TextField()),
                ('answered_at', models.DateTimeField(auto_now_add=True)),
                ('session', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='answers', to='core.interviewsession')),
            ],
            options={
                'db_table': 'interview_answers',
                'ordering': ['order'],
            },
        ),
        migrations.CreateModel(
            name='AnswerEvaluation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('per_answer', models.JSONField(blank=True, default=list)),
                ('interview_score', models.FloatField(validators=[django.core.validators.MinValueValidator(0), django.core.validators.MaxValueValidator(100)])),
                ('final_score', models.FloatField(validators=[django.core.validators.MinValueValidator(0), django.core.validators.MaxValueValidator(100)])),
                ('strengths', models.JSONField(blank=True, default=list)),
                ('concerns', models.JSONField(blank=True, default=list)),
                ('final_recommendation', models.CharField(choices=[('hire', 'Hire'), ('hold', 'Hold'), ('reject', 'Reject')], max_length=10)),
                ('summary', models.TextField(blank=True)),
                ('raw_report', models.JSONField(blank=True, default=dict)),
                ('generated_at', models.DateTimeField(auto_now_add=True)),
                ('session', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='evaluation', to='core.interviewsession')),
            ],
            options={
                'db_table': 'answer_evaluations',
                'ordering': ['-generated_at'],
            },
        ),
        migrations.AddConstraint(
            model_name='interviewsession',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['invited', 'in_progress'])), fields=('candidate',), name='one_active_interview_candidate'),
        ),
        migrations.AddConstraint(
            model_name='interviewsession',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['invited', 'in_progress'])), fields=('candidate_number',), name='one_active_interview_phone'),
        ),
        migrations.AlterUniqueTogether(
            name='interviewanswer',
            unique_together={('session', 'order')},
        ),
        migrations.AddConstraint(
            model_name='answerevaluation',
            constraint=models.CheckConstraint(condition=models.Q(('interview_score__gte', 0), ('interview_score__lte', 100)), name='evaluation_interview_score_range'),
        ),
        migrations.AddConstraint(
            model_name='answerevaluation',
            constraint=models.CheckConstraint(condition=models.Q(('final_score__gte', 0), ('final_score__lte', 100)), name='evaluation_final_score_range'),
        ),
    ]
