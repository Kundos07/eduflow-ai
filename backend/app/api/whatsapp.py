"""
WhatsApp webhook.

Meta calls this in two very different ways:

1. GET  /webhook/whatsapp  — sent ONCE when you save the webhook config
   in the Meta dashboard. Meta sends a challenge value and expects us
   to echo it back, PROVING we control this URL and know the shared
   verify token. This is a one-time handshake, not a real message.

2. POST /webhook/whatsapp  — sent EVERY TIME a WhatsApp event happens
   (a message arrives, a message status changes, etc). This is the
   real traffic we care about.

No authentication (JWT) applies here — Meta isn't a logged-in user of
our system, it's calling us directly. Instead, trust comes from the
verify token (step 1) and, eventually, a request-signature check
(we'll add that before going to production).
"""

from fastapi import APIRouter, Request, Response, Query
import logging

from app.core.config import settings
from app.db.supabase_client import supabase
from app.services.whatsapp_client import send_text_message
from app.services.groq_client import generate_reply
from app.services.admissions_flow import handle_message as handle_admissions_flow

router = APIRouter(prefix="/webhook", tags=["whatsapp"])
logger = logging.getLogger("whatsapp_webhook")


@router.get("/whatsapp")
def verify_webhook(
    hub_mode: str = Query(alias="hub.mode"),
    hub_verify_token: str = Query(alias="hub.verify_token"),
    hub_challenge: str = Query(alias="hub.challenge"),
):
    """
    One-time handshake Meta performs when you click "Verify and save"
    in the dashboard. We check the token they sent matches our own
    secret, then echo back their challenge value to prove it.
    """
    if hub_mode == "subscribe" and hub_verify_token == settings.WHATSAPP_VERIFY_TOKEN:
        logger.info("Webhook verified successfully.")
        # Must return the raw challenge as plain text, not JSON.
        return Response(content=hub_challenge, media_type="text/plain")

    logger.warning("Webhook verification failed: token mismatch.")
    return Response(content="Verification failed", status_code=403)


def _extract_message(payload: dict) -> tuple[str, str, str] | None:
    """
    WhatsApp's payload is deeply nested (see the raw log from our last
    test). This function digs through it safely and returns
    (sender_phone_number, message_text, receiving_phone_number_id) —
    or None if this particular webhook call wasn't actually a new text
    message (e.g. it could be a delivery-status update instead, which
    has a different shape).

    The "receiving_phone_number_id" (value.metadata.phone_number_id)
    is OUR business's WhatsApp number ID — the one the message was
    sent TO. Since each school will eventually have its own WhatsApp
    number, this is how we know which school this conversation
    belongs to.
    """
    try:
        entry = payload["entry"][0]
        change = entry["changes"][0]
        value = change["value"]

        # Not every webhook call contains a "messages" key — status
        # updates (delivered/read receipts) land here too, and don't.
        if "messages" not in value:
            return None

        message = value["messages"][0]
        sender = message["from"]
        phone_number_id = value["metadata"]["phone_number_id"]

        # We only handle plain text messages for now. Images, audio,
        # location pins etc. have a different shape — we'll add
        # support for those later as needed.
        if message.get("type") != "text":
            return None

        text = message["text"]["body"]
        return sender, text, phone_number_id

    except (KeyError, IndexError):
        # Malformed or unexpected payload shape — log and move on
        # rather than crashing the whole webhook handler.
        logger.warning(f"Could not parse message from payload: {payload}")
        return None


def _get_school_by_phone_number_id(phone_number_id: str) -> dict | None:
    """
    Looks up which school owns this WhatsApp phone number. Returns
    None if no school is configured for it yet (we still reply, just
    without any school-specific knowledge — safer than going silent).
    """
    result = (
        supabase.table("schools")
        .select("id, name")
        .eq("whatsapp_phone_number_id", phone_number_id)
        .execute()
    )
    if result.data:
        return result.data[0]
    return None


def _get_knowledge_base_text(school_id: str) -> str:
    """
    Pulls all knowledge base entries for a school and joins them into
    one block of text to hand to the AI as context. Simple approach —
    fine for a handful of FAQ entries; we'll move to proper vector
    search (RAG) once a school's content grows too large to fit this
    way efficiently.
    """
    result = (
        supabase.table("knowledge_base")
        .select("title, content")
        .eq("school_id", school_id)
        .execute()
    )
    if not result.data:
        return ""

    return "\n\n".join(f"{row['title']}: {row['content']}" for row in result.data)


@router.post("/whatsapp")
async def receive_message(request: Request):
    """
    Real incoming events land here. We parse out who sent what, then
    send back a reply. For now the reply is a fixed placeholder — next
    lesson we'll swap this for a real AI-generated response.
    """
    payload = await request.json()
    logger.info(f"Incoming WhatsApp payload: {payload}")

    parsed = _extract_message(payload)

    # Always return 200 quickly regardless of what we do next — Meta
    # will retry/backoff aggressively if we don't acknowledge receipt.
    if parsed is None:
        return {"status": "ignored"}

    sender, text, phone_number_id = parsed
    logger.info(f"Message from {sender}: {text!r}")

    school = _get_school_by_phone_number_id(phone_number_id)
    school_id = school["id"] if school else None

    # --- Try the structured admissions flow first ---
    flow_reply = handle_admissions_flow(sender, text, school_id)

    if flow_reply is not None:
        # The flow handled this message (menu, or a step in progress).
        send_text_message(to=sender, body=flow_reply)
        return {"status": "received"}

    # --- Not part of a structured flow: fall back to general AI Q&A ---
    if school:
        knowledge = _get_knowledge_base_text(school["id"])
        logger.info(f"Message belongs to school: {school['name']}")
    else:
        knowledge = ""
        logger.warning(f"No school found for phone_number_id={phone_number_id}")

    reply = generate_reply(text, school_name=school["name"] if school else None, knowledge=knowledge)
    send_text_message(to=sender, body=reply)

    return {"status": "received"}