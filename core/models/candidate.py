from django.db import models
from django.core.validators import RegexValidator

class Candidate(models.Model):
    full_name = models.CharField(max_length=200)
    email = models.EmailField(unique=True)
    phone = models.CharField(
        max_length=30,
        validators=[
            RegexValidator(
                regex=r'^\+?[0-9]{7,15}\Z',
                message=(
                    'Enter 7 to 15 digits, optionally starting with +.'
                ),
            ),
        ],
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['full_name']

    def __str__(self):
        return self.full_name