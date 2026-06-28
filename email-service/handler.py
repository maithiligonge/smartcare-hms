"""
Serverless email function — handler.py
Supports two triggers:
  - SIGNUP_WELCOME
  - BOOKING_CONFIRMATION
Triggered via HTTP POST by the Django HMS backend.
Emails sent via Gmail SMTP (or any SMTP provider).
"""

import json
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

# ── Config (set these as env vars or in serverless.yml environment section) ──
SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", 587))
SMTP_USER = os.environ.get("SMTP_USER", "your_email@gmail.com")
SMTP_PASS = os.environ.get("SMTP_PASS", "your_app_password")
FROM_NAME = os.environ.get("FROM_NAME", "SmartCare HMS")


# ── Email templates ──────────────────────────────────────────────────────────

def render_signup_welcome(payload: dict) -> tuple[str, str]:
    name = payload.get("name", "User")
    role = payload.get("role", "user").title()
    subject = f"Welcome to SmartCare HMS, {name}!"
    html = f"""
    <div style="font-family:Segoe UI,sans-serif;max-width:520px;margin:0 auto;padding:2rem;border:1px solid #e2e8f0;border-radius:10px;">
      <h2 style="color:#2563eb;">Welcome to SmartCare HMS 🏥</h2>
      <p>Hi <strong>{name}</strong>,</p>
      <p>Your account has been created successfully as a <strong>{role}</strong>.</p>
      {"<p>You can now set your availability slots and manage appointments.</p>" if role == "Doctor"
       else "<p>You can now browse doctors and book appointments at your convenience.</p>"}
      <p style="margin-top:1.5rem;color:#64748b;font-size:.85rem;">— SmartCare HMS Team</p>
    </div>
    """
    return subject, html


def render_booking_confirmation(payload: dict) -> tuple[str, str]:
    patient_name = payload.get("patient_name", "Patient")
    doctor_name = payload.get("doctor_name", "Doctor")
    date = payload.get("date", "")
    time = payload.get("time", "")
    subject = f"Appointment Confirmed – {doctor_name} on {date}"
    html = f"""
    <div style="font-family:Segoe UI,sans-serif;max-width:520px;margin:0 auto;padding:2rem;border:1px solid #e2e8f0;border-radius:10px;">
      <h2 style="color:#16a34a;">Appointment Confirmed ✅</h2>
      <p>Hi <strong>{patient_name}</strong>,</p>
      <p>Your appointment has been successfully booked.</p>
      <table style="width:100%;border-collapse:collapse;margin:1rem 0;">
        <tr>
          <td style="padding:.5rem;color:#64748b;width:120px;">Doctor</td>
          <td style="padding:.5rem;"><strong>{doctor_name}</strong></td>
        </tr>
        <tr style="background:#f8fafc;">
          <td style="padding:.5rem;color:#64748b;">Date</td>
          <td style="padding:.5rem;">{date}</td>
        </tr>
        <tr>
          <td style="padding:.5rem;color:#64748b;">Time</td>
          <td style="padding:.5rem;">{time}</td>
        </tr>
      </table>
      <p style="color:#64748b;font-size:.85rem;">This appointment has also been added to your Google Calendar (if connected).</p>
      <p style="margin-top:1.5rem;color:#64748b;font-size:.85rem;">— SmartCare HMS Team</p>
    </div>
    """
    return subject, html


# ── SMTP sender ──────────────────────────────────────────────────────────────

def send_smtp_email(to: str, subject: str, html_body: str):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{FROM_NAME} <{SMTP_USER}>"
    msg["To"] = to
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.ehlo()
        server.starttls()
        server.login(SMTP_USER, SMTP_PASS)
        server.sendmail(SMTP_USER, to, msg.as_string())


# ── Lambda handler ───────────────────────────────────────────────────────────

def send_email(event, context):
    """
    HTTP POST handler — called by Django HMS backend.
    Expected JSON body: { "trigger": "SIGNUP_WELCOME"|"BOOKING_CONFIRMATION", "to": "...", ...fields }
    """
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _response(400, {"error": "Invalid JSON body"})

    trigger = body.get("trigger")
    to = body.get("to")

    if not trigger or not to:
        return _response(400, {"error": "Missing required fields: trigger, to"})

    try:
        if trigger == "SIGNUP_WELCOME":
            subject, html = render_signup_welcome(body)
        elif trigger == "BOOKING_CONFIRMATION":
            subject, html = render_booking_confirmation(body)
        else:
            return _response(400, {"error": f"Unknown trigger: {trigger}"})

        send_smtp_email(to, subject, html)
        print(f"[EMAIL] {trigger} → {to}")
        return _response(200, {"status": "sent", "trigger": trigger, "to": to})

    except Exception as exc:
        print(f"[EMAIL ERROR] {trigger}: {exc}")
        return _response(500, {"error": str(exc)})


def _response(status_code: int, body: dict):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }
