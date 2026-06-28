# SmartCare HMS — Mini Hospital Management System

A Django-based Hospital Management System with role-based access, optimistic-locking slot booking, Google Calendar integration, and a separate Python serverless email notification service.

---

## Setup and Run

### Prerequisites

- Python 3.11+
- PostgreSQL (running locally)
- Node.js 18+ and npm (for serverless-offline)
- A Google Cloud project with Calendar API enabled ([guide](https://console.cloud.google.com/))
- A Gmail account with an App Password (2FA must be on)

---

### 1. Clone and configure environment

```bash
git clone https://github.com/<your-username>/smartcare-hms.git
cd smartcare-hms
cp .env.example .env
# Fill in .env with your PostgreSQL, Google OAuth2, and SMTP credentials
```

---

### 2. Set up the Django app

```bash
cd hms
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r ../requirements.txt

# Create the database
psql -U postgres -c "CREATE DATABASE hms_db;"

# Run migrations
python manage.py makemigrations accounts appointments
python manage.py migrate

# Create a superuser (optional, for Django admin)
python manage.py createsuperuser

# Start the Django dev server
python manage.py runserver
```

Django app runs at: **http://localhost:8000**

---

### 3. Set up and run the serverless email service

In a **separate terminal**:

```bash
cd email-service
npm install

# Set SMTP env vars (or rely on .env values exported to shell)
export SMTP_USER=your_email@gmail.com
export SMTP_PASS=your_gmail_app_password

npx serverless offline
```

Email service runs at: **http://localhost:3000/dev/send-email**

---

### 4. Google Calendar OAuth2 setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a project → enable **Google Calendar API**
3. Create OAuth2 credentials → Web application
4. Add Authorized redirect URI: `http://localhost:8000/accounts/google/callback/`
5. Copy Client ID and Client Secret into your `.env`
6. After logging in, click **Connect Google Cal** in the nav bar

---

### 5. Test the email service directly (optional)

```bash
curl -X POST http://localhost:3000/dev/send-email \
  -H "Content-Type: application/json" \
  -d '{"trigger":"SIGNUP_WELCOME","to":"test@example.com","name":"Mangesh","role":"doctor"}'
```

---

## System Architecture

### How the Django app and serverless email service connect

The Django backend and the serverless email function are **completely decoupled**. They communicate via HTTP only.

```
[Browser]
    │
    ▼
[Django HMS — :8000]
    │  POST /dev/send-email (JSON)
    ▼
[Serverless Email Service — :3000]  ←── serverless-offline
    │  SMTP
    ▼
[Gmail / SMTP Provider]
```

When a booking is confirmed or a user signs up, Django calls `appointments/email_service.py → send_email()`, which fires a POST to the serverless function's HTTP endpoint. The serverless function is entirely stateless — it receives a JSON payload with a `trigger` field and `to` address, renders the appropriate HTML email, and sends it via SMTP.

**Failure isolation:** email failures are caught and logged but never propagate to the main request. A broken email service cannot crash or roll back a booking.

---

### Data model

```
User (AbstractUser)
  ├── role: 'doctor' | 'patient'
  ├── google_access_token
  ├── google_refresh_token
  └── google_token_expiry

AvailabilitySlot
  ├── doctor → User(role=doctor)
  ├── date, start_time, end_time
  ├── is_booked (bool)
  └── version (int)  ← optimistic locking

Booking
  ├── slot → AvailabilitySlot (OneToOne)
  ├── patient → User(role=patient)
  ├── booked_at
  ├── doctor_calendar_event_id
  └── patient_calendar_event_id
```

The `OneToOne` relationship between `Booking` and `AvailabilitySlot` enforces at the database level that a slot can only ever have one booking — a structural guarantee on top of the application-level optimistic lock.

---

### Role-based access

Role-based access is enforced through two custom decorators: `@doctor_required` and `@patient_required` (in `accounts/decorators.py`). Every sensitive view is protected at the function level — not just at the template level.

- Doctors can only access slot creation, slot deletion (their own), and their own dashboard.
- Patients can only access the doctor list, slot viewing, booking, and their own dashboard.
- A patient trying to hit `/slots/create/` is caught by `@doctor_required` and redirected.

The custom `User` model extends `AbstractUser` with a `role` field. Helper methods `is_doctor()` and `is_patient()` keep the decorator logic clean.

---

### Google Calendar integration

After a booking is confirmed, `calendar_service.py → create_calendar_event()` is called for both the doctor and the patient using their individually stored OAuth2 tokens.

- Tokens are loaded from the database via `accounts/views.py → get_google_credentials()`.
- Expired tokens are auto-refreshed using `google.oauth2.credentials.Credentials.refresh()`.
- The refreshed access token is saved back to the DB immediately.
- If either user hasn't connected Google Calendar, their event creation is skipped silently — the booking still succeeds.
- Event IDs are saved on the `Booking` record so they can be referenced later (e.g. for cancellation).

---

## The Design Decision

### The problem: handling concurrent slot booking

Two patients can attempt to book the same slot at exactly the same time. Without protection, both requests read `is_booked=False`, both pass the check, and both create a `Booking` — double-booking the slot.

This is a classic write-after-read race condition and it requires explicit handling.

---

### Option A — Pessimistic locking (`SELECT FOR UPDATE`)

Acquire a database row lock at the start of the booking transaction. Any concurrent request trying to read the same row blocks until the lock is released.

```python
with transaction.atomic():
    slot = AvailabilitySlot.objects.select_for_update().get(id=slot_id, is_booked=False)
    slot.is_booked = True
    slot.save()
    Booking.objects.create(slot=slot, patient=request.user)
```

**Problem:** the lock is held for the entire duration of the transaction — which in this system includes Google Calendar API calls and potentially slow SMTP I/O. If Calendar API takes 2 seconds, that row is locked for 2 seconds, blocking every other request to that slot (and potentially others in the same transaction).

---

### Option B — Optimistic locking (version field) ✓ — what I chose

Add a `version` integer field to `AvailabilitySlot`. On every booking attempt, issue a conditional `UPDATE`:

```python
rows_updated = AvailabilitySlot.objects.filter(
    id=slot.id,
    version=old_version,      # stale if someone else already updated
    is_booked=False,
).update(is_booked=True, version=old_version + 1)

if rows_updated == 0:
    raise IntegrityError("Slot taken — version mismatch")
```

If two requests run simultaneously, both read `version=0`. The first `UPDATE` succeeds (sets version to 1). The second `UPDATE`'s `WHERE version=0` matches nothing → `rows_updated=0` → detected as a conflict → user shown a "slot just taken" message.

**Why I chose this:**

1. **No lock held during side-effects.** The transaction closes immediately after the `UPDATE`. Google Calendar and email calls happen outside the transaction with no contention at all.

2. **Better performance under real load.** Optimistic locking has zero overhead when there is no collision — which is the normal case. Pessimistic locking adds lock acquisition cost to every single request, collision or not.

3. **Correct for the domain.** Slot collisions on a local HMS are rare. Optimistic locking is the right tool when conflicts are uncommon and the cost of a retry is low. Pessimistic locking is appropriate when conflicts are frequent and retries are expensive — neither is true here.

4. **The DB has a structural safety net anyway.** `Booking` has a `OneToOneField` to `AvailabilitySlot`, so even if the optimistic lock somehow failed, the DB would raise an `IntegrityError` on the second `INSERT`.

The tradeoff: the user whose request lost the race gets an error message and must choose another slot. This is acceptable UX — it's honest, immediate feedback rather than a silent double-booking.

---

## Limitations

### What would break in production

1. **Google tokens stored in plaintext.** The `google_access_token` and `google_refresh_token` columns are unencrypted. In production these must be encrypted at rest using a library like `django-fernet-fields` or stored in a secrets manager.

2. **No token per-user isolation for Calendar.** The current implementation assumes one Google account per user and does a best-effort event creation. If a user revokes access mid-session, the next Calendar call fails silently. Production needs a proper token refresh queue and error recovery path.

3. **Email service has no auth.** The serverless endpoint accepts any POST request. In production it needs an API key or request signing between Django and the function.

4. **Serverless-offline is single-threaded Python.** The local serverless-offline setup runs synchronously. Under production load the email function would need concurrency controls and a dead-letter queue for failed sends.

5. **No slot soft-delete.** When a doctor deletes a future slot, it disappears from the DB. A cancelled-slot history would be valuable for audit trails in a real HMS.

6. **Race condition under extreme load.** The optimistic lock handles two simultaneous requests correctly. Under very high concurrency (unlikely for a local HMS but possible at scale), repeated collisions could cause a poor patient experience. A retry loop with exponential backoff would address this.

### What I would fix first

Token encryption — it is the highest-severity issue. Storing OAuth2 refresh tokens in plaintext is a security vulnerability regardless of deployment environment. This would be the first thing addressed before any real users touch the system.
