import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0002_interviewsession_interviewanswer_answerevaluation_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='candidate',
            name='phone',
            field=models.CharField(max_length=30, validators=[django.core.validators.RegexValidator(message='Enter 7 to 15 digits, optionally starting with +.', regex='^\\+?[0-9]{7,15}\\Z')]),
        ),
    ]
