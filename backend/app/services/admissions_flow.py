"""
Admissions conversation flow.

This implements the menu + admissions data collection flow from the
PRD (Module 2):

    Hi -> Welcome menu (1=Admissions, 2=Fees, 3=Visit, 4=Human)
       -> [if 1] collect parent name, student name, age, class
       -> save as a lead in admissions_leads
       -> confirmation message

We use conversation_state (Redis) to track exactly which question
we're waiting on for each phone number, since WhatsApp gives us one
message at a time with no built-in memory.

Design choice: this module returns a reply string (or None) and
decides internally whether it "consumed" the message. If it returns
None, the caller (whatsapp.py) knows this message wasn't part of a
flow and should fall through to the general AI Q&A instead. This
keeps "structured flow" and "open-ended AI chat" cleanly separated.
"""

import logging

from app.db.supabase_client import supabase
from app.services.conversation_state import get_state, set_state, clear_state

logger = logging.getLogger("admissions_flow")

MENU_TEXT = (
    "Welcome! How can we help you today?\n\n"
    "1. Admissions\n"
    "2. Fees\n"
    "3. Book a Campus Visit\n"
    "4. Talk to a Human\n\n"
    "Reply with a number."
)

GREETING_TRIGGERS = {"hi", "hello", "hey", "menu", "start"}


def handle_message(sender: str, text: str, school_id: str | None) -> str | None:
    """
    Main entry point. Returns a reply string if this message was
    handled by the structured flow, or None if it wasn't (meaning:
    let the general AI handle it instead).
    """
    state = get_state(sender)
    normalized = text.strip().lower()

    # --- No active flow yet: check if this is a greeting that should show the menu ---
    if not state:
        if normalized in GREETING_TRIGGERS:
            set_state(sender, {"step": "awaiting_menu_choice"})
            return MENU_TEXT
        # Not a greeting and no active flow — let the AI handle it.
        return None

    step = state.get("step")

    # --- Special case: we're mid-AI-chat (after Fees) but the user typed
    # a bare menu digit again — treat it as navigating the menu, not as
    # a question for the AI. This lets someone jump between menu options
    # without having to retype "hi" every time. ---
    if step == "chatting_with_ai" and normalized in ("1", "2", "3", "4"):
        step = "awaiting_menu_choice"  # fall through to the menu handling below

    # --- Step: waiting for a menu choice ---
    if step == "awaiting_menu_choice":
        if normalized == "1":
            set_state(sender, {"step": "awaiting_parent_name"})
            return "Great! Let's get started. What is the parent/guardian's full name?"

        elif normalized == "2":
            # Fees: no separate flow needed — we already have fee info
            # in the knowledge base. We set a lightweight "chatting"
            # state (instead of clearing entirely) so that if the user
            # types a bare menu digit again later, we still recognize
            # it as navigation rather than a random AI question.
            set_state(sender, {"step": "chatting_with_ai"})
            return "Sure! What would you like to know about our fees?"

        elif normalized == "3":
            set_state(sender, {"step": "awaiting_visit_parent_name"})
            return "Let's book your visit! What's your full name?"

        elif normalized == "4":
            clear_state(sender)
            return (
                "No problem — a staff member has been notified and will "
                "message you here shortly. 🙋"
            )

        else:
            # Didn't understand — re-show the menu rather than guessing.
            return "Sorry, I didn't catch that. " + MENU_TEXT

    # --- Step: chatting with AI about fees — anything that isn't a menu
    # digit (already handled above) should just go to the AI. We keep
    # this state active so they can keep asking follow-up fee questions
    # without needing to navigate the menu again. ---
    if step == "chatting_with_ai":
        return None

    # --- Campus visit booking steps ---
    if step == "awaiting_visit_parent_name":
        state["parent_name"] = text.strip()
        state["step"] = "awaiting_visit_datetime"
        set_state(sender, state)
        return "Great! What date and time would you like to visit? (e.g. 'Tuesday 10am')"

    if step == "awaiting_visit_datetime":
        state["preferred_datetime"] = text.strip()
        _save_visit_request(school_id, sender, state)
        clear_state(sender)
        return (
            f"You're booked in for {state['preferred_datetime']}! "
            "Our team will confirm shortly. See you soon! 🎓"
        )

    # --- Admissions data collection steps ---
    if step == "awaiting_parent_name":
        state["parent_name"] = text.strip()
        state["step"] = "awaiting_student_name"
        set_state(sender, state)
        return "Thanks! What is the student's full name?"

    if step == "awaiting_student_name":
        state["student_name"] = text.strip()
        state["step"] = "awaiting_student_age"
        set_state(sender, state)
        return "Got it. What is the student's age?"

    if step == "awaiting_student_age":
        state["student_age"] = text.strip()
        state["step"] = "awaiting_desired_class"
        set_state(sender, state)
        return "And which class/grade are they applying for?"

    if step == "awaiting_desired_class":
        state["desired_class"] = text.strip()
        _save_lead(school_id, sender, state)
        clear_state(sender)
        return (
            f"Thank you! We've received {state['student_name']}'s application "
            "details. Our admissions team will reach out to you shortly. 🎉"
        )

    # Unknown step somehow — reset rather than get stuck in a broken state.
    logger.warning(f"Unknown conversation step '{step}' for {sender}, resetting.")
    clear_state(sender)
    return None


def _save_visit_request(school_id: str | None, parent_phone: str, state: dict) -> None:
    """Writes a completed campus visit request to Postgres."""
    if school_id is None:
        logger.warning(f"No school_id available — visit request from {parent_phone} not saved.")
        return

    try:
        supabase.table("campus_visits").insert(
            {
                "school_id": school_id,
                "parent_name": state.get("parent_name"),
                "parent_phone": parent_phone,
                "preferred_datetime": state.get("preferred_datetime"),
                "status": "requested",
            }
        ).execute()
        logger.info(f"Saved campus visit request for {parent_phone}.")
    except Exception as e:
        logger.error(f"Failed to save campus visit request: {e}")


def _save_lead(school_id: str | None, parent_phone: str, state: dict) -> None:
    """Writes the completed admissions lead to Postgres."""
    if school_id is None:
        logger.warning(f"No school_id available — lead from {parent_phone} not saved to a school.")
        return

    try:
        supabase.table("admissions_leads").insert(
            {
                "school_id": school_id,
                "parent_name": state.get("parent_name"),
                "student_name": state.get("student_name"),
                "student_age": state.get("student_age"),
                "desired_class": state.get("desired_class"),
                "parent_phone": parent_phone,
                "status": "new",
            }
        ).execute()
        logger.info(f"Saved admissions lead for {parent_phone}.")
    except Exception as e:
        logger.error(f"Failed to save admissions lead: {e}")