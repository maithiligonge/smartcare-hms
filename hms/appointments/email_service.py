import logging
import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def send_email(trigger_type: str, payload: dict):
    """
    Call the serverless email function via its HTTP endpoint.
    trigger_type: 'SIGNUP_WELCOME' | 'BOOKING_CONFIRMATION'
    payload: dict with keys expected by the function
    """
    url = settings.EMAIL_SERVICE_URL
    body = {'trigger': trigger_type, **payload}
    try:
        resp = requests.post(url, json=body, timeout=5)
        resp.raise_for_status()
        logger.info(f"Email sent: {trigger_type} to {payload.get('to')}")
        return True
    except Exception as exc:
        # Email failure should never crash the main booking flow
        logger.error(f"Email service error ({trigger_type}): {exc}")
        return False
