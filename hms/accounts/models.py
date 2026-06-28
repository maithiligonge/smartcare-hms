from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    DOCTOR = 'doctor'
    PATIENT = 'patient'
    ROLE_CHOICES = [(DOCTOR, 'Doctor'), (PATIENT, 'Patient')]

    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    # Google OAuth2 tokens stored encrypted in DB
    google_access_token = models.TextField(blank=True, null=True)
    google_refresh_token = models.TextField(blank=True, null=True)
    google_token_expiry = models.DateTimeField(blank=True, null=True)

    def is_doctor(self):
        return self.role == self.DOCTOR

    def is_patient(self):
        return self.role == self.PATIENT

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({self.role})"
