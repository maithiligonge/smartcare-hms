from django.db import models
from django.conf import settings
from django.utils import timezone


class AvailabilitySlot(models.Model):
    doctor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='availability_slots',
        limit_choices_to={'role': 'doctor'},
    )
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_booked = models.BooleanField(default=False)

    # Optimistic locking: version field incremented on every save.
    # When two patients try to book the same slot simultaneously,
    # the second UPDATE hits version mismatch → 0 rows updated → raises exception.
    version = models.IntegerField(default=0)

    class Meta:
        ordering = ['date', 'start_time']
        unique_together = ('doctor', 'date', 'start_time')  # DB-level safety net

    def is_future(self):
        slot_dt = timezone.datetime.combine(self.date, self.start_time)
        slot_dt = timezone.make_aware(slot_dt)
        return slot_dt > timezone.now()

    def __str__(self):
        return f"Dr.{self.doctor.last_name} | {self.date} {self.start_time}-{self.end_time}"


class Booking(models.Model):
    slot = models.OneToOneField(AvailabilitySlot, on_delete=models.CASCADE, related_name='booking')
    patient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='bookings',
        limit_choices_to={'role': 'patient'},
    )
    booked_at = models.DateTimeField(auto_now_add=True)
    doctor_calendar_event_id = models.CharField(max_length=255, blank=True, null=True)
    patient_calendar_event_id = models.CharField(max_length=255, blank=True, null=True)

    def __str__(self):
        return f"{self.patient.get_full_name()} → {self.slot}"
