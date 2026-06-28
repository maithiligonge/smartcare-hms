from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction, IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import doctor_required, patient_required
from accounts.models import User
from accounts.views import get_google_credentials
from .calendar_service import create_calendar_event
from .email_service import send_email
from .forms import AvailabilitySlotForm
from .models import AvailabilitySlot, Booking


@login_required
def dashboard(request):
    user = request.user
    if user.is_doctor():
        slots = AvailabilitySlot.objects.filter(doctor=user).order_by('date', 'start_time')
        return render(request, 'dashboard/doctor.html', {'slots': slots})
    else:
        bookings = Booking.objects.filter(patient=user).select_related('slot__doctor')
        return render(request, 'dashboard/patient.html', {'bookings': bookings})


# ─── Doctor views ──────────────────────────────────────────────────────────────

@doctor_required
def create_slot(request):
    if request.method == 'POST':
        form = AvailabilitySlotForm(request.POST)
        if form.is_valid():
            slot = form.save(commit=False)
            slot.doctor = request.user
            slot.save()
            messages.success(request, "Availability slot added.")
            return redirect('dashboard')
    else:
        form = AvailabilitySlotForm()
    return render(request, 'appointments/create_slot.html', {'form': form})


@doctor_required
def delete_slot(request, slot_id):
    slot = get_object_or_404(AvailabilitySlot, id=slot_id, doctor=request.user)
    if not slot.is_booked:
        slot.delete()
        messages.success(request, "Slot deleted.")
    else:
        messages.error(request, "Cannot delete a booked slot.")
    return redirect('dashboard')


# ─── Patient views ─────────────────────────────────────────────────────────────

@patient_required
def doctor_list(request):
    doctors = User.objects.filter(role='doctor')
    return render(request, 'appointments/doctor_list.html', {'doctors': doctors})


@patient_required
def doctor_slots(request, doctor_id):
    doctor = get_object_or_404(User, id=doctor_id, role='doctor')
    now = timezone.now()
    slots = AvailabilitySlot.objects.filter(
        doctor=doctor,
        is_booked=False,
        date__gte=now.date(),
    ).order_by('date', 'start_time')
    # Filter out past slots on today
    slots = [s for s in slots if s.is_future()]
    return render(request, 'appointments/doctor_slots.html', {'doctor': doctor, 'slots': slots})


@patient_required
def book_slot(request, slot_id):
    """
    OPTIMISTIC LOCKING implementation:
    1. Read the slot and capture its current version number.
    2. Verify it's still free.
    3. Issue an UPDATE ... WHERE id=slot_id AND version=old_version AND is_booked=False.
    4. Check rows_updated. If 0, someone else booked it first → show error.
    5. If 1, create the Booking record inside the same transaction.

    Why optimistic over SELECT FOR UPDATE (pessimistic):
    Pessimistic locks hold a DB lock for the entire request cycle including
    any slow I/O (Calendar API, email). Optimistic locking has zero lock
    contention under normal load and only retries on the rare simultaneous
    collision — far better for a local HMS where collisions are uncommon.
    """
    slot = get_object_or_404(AvailabilitySlot, id=slot_id, is_booked=False)

    if not slot.is_future():
        messages.error(request, "This slot is no longer available.")
        return redirect('doctor_slots', doctor_id=slot.doctor.id)

    if request.method != 'POST':
        return render(request, 'appointments/confirm_booking.html', {'slot': slot})

    old_version = slot.version
    new_version = old_version + 1

    try:
        with transaction.atomic():
            # Optimistic locking: update only if version unchanged AND slot still free
            rows_updated = AvailabilitySlot.objects.filter(
                id=slot.id,
                version=old_version,
                is_booked=False,
            ).update(is_booked=True, version=new_version)

            if rows_updated == 0:
                # Concurrent booking won — our version is stale
                raise IntegrityError("Slot was just booked by someone else.")

            booking = Booking.objects.create(slot=slot, patient=request.user)

    except IntegrityError:
        messages.error(request, "Sorry, this slot was just taken. Please choose another.")
        return redirect('doctor_slots', doctor_id=slot.doctor.id)

    # ── Post-booking side-effects (outside transaction — failures are non-fatal) ──

    # Google Calendar
    doctor_creds = get_google_credentials(slot.doctor)
    patient_creds = get_google_credentials(request.user)
    description = f"HMS appointment via SmartCare HMS"

    doc_event_id = create_calendar_event(
        doctor_creds,
        f"Appointment with {request.user.get_full_name()}",
        slot.date, slot.start_time, slot.end_time, description,
    )
    pat_event_id = create_calendar_event(
        patient_creds,
        f"Appointment with Dr. {slot.doctor.last_name}",
        slot.date, slot.start_time, slot.end_time, description,
    )
    if doc_event_id or pat_event_id:
        Booking.objects.filter(id=booking.id).update(
            doctor_calendar_event_id=doc_event_id,
            patient_calendar_event_id=pat_event_id,
        )

    # Email confirmation
    send_email('BOOKING_CONFIRMATION', {
        'to': request.user.email,
        'patient_name': request.user.get_full_name(),
        'doctor_name': f"Dr. {slot.doctor.get_full_name()}",
        'date': str(slot.date),
        'time': f"{slot.start_time.strftime('%H:%M')} – {slot.end_time.strftime('%H:%M')}",
    })

    messages.success(request, f"Booking confirmed with Dr. {slot.doctor.last_name}!")
    return redirect('dashboard')
