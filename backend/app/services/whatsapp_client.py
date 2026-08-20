"""
WhatsApp send-message client.

Separate from the webhook file on purpose: the webhook (whatsapp.py)
handles INCOMING events, this file handles OUTGOING replies. Keeping
"receive" and "send" logic in different files makes each easier to
reason about — the webhook parses what came in, this module is only
concerned with making one specific outbound API call correctly.
"""

import httpx
import logging

from app.core.config import settings

logger = logging.getLogger("whatsapp_send")

WHATSAPP_API_URL = f"https://graph.facebook.com/v20.0/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"


def send_text_message(to: str, body: str) -> None:
    """
    Sends a plain text WhatsApp message.

    `to` must be the recipient's phone number in international format,
    no "+" or leading zeros — exactly the format WhatsApp gives us
    back in the incoming webhook's "from" field (e.g. "2348168232720").
    """
    headers = {
        "Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }

    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": body},
    }

    try:
        response = httpx.post(WHATSAPP_API_URL, headers=headers, json=payload, timeout=10)
        response.raise_for_status()
        logger.info(f"Sent WhatsApp reply to {to}: {body!r}")
    except httpx.HTTPStatusError as e:
        # Log the full response body — Meta's error messages are
        # actually descriptive (e.g. "token expired", "invalid recipient")
        # and we want that detail, not just the status code.
        logger.error(f"Failed to send WhatsApp message: {e.response.text}")
    except Exception as e:
        logger.error(f"Unexpected error sending WhatsApp message: {e}")