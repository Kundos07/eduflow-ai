"""
Groq AI client.

Groq's API is OpenAI-compatible, so we just send a plain HTTP POST —
no special SDK needed. This keeps our dependency list small and
means swapping to a different provider later (OpenAI, etc.) is a
small change, not a rewrite, since the request shape is nearly
identical.
"""

import httpx
import logging

from app.core.config import settings

logger = logging.getLogger("groq_client")

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

# Llama 3.3 70B — a good balance of quality and speed for FAQ-style
# WhatsApp replies. We can swap this model name later with no other
# code changes if we want something faster/cheaper or smarter.
MODEL = "llama-3.3-70b-versatile"

SYSTEM_PROMPT = (
    "You are a helpful WhatsApp assistant for a school. "
    "Answer parent and student questions clearly and concisely, "
    "in a warm, professional tone. Keep replies short — this is "
    "WhatsApp, not email. If you don't know something specific "
    "about the school (like exact fees or dates), say so honestly "
    "and suggest they contact the school office directly."
)


def generate_reply(user_message: str, school_name: str | None = None, knowledge: str = "") -> str:
    """
    Sends the user's message to Groq and returns the AI's reply text.
    Falls back to a safe default message if anything goes wrong —
    a WhatsApp bot should never just go silent on a real parent.

    `school_name` and `knowledge` let us build a system prompt
    specific to ONE school — this is what makes the bot multi-tenant
    instead of a single generic assistant.
    """
    if school_name:
        system_prompt = (
            f"You are a helpful WhatsApp assistant for {school_name}. "
            "Answer parent and student questions clearly and concisely, "
            "in a warm, professional tone. Keep replies short — this is "
            "WhatsApp, not email. Use ONLY the information provided below "
            "about the school. If the answer isn't in this information, "
            "say so honestly and suggest they contact the school office "
            "directly — never make up specific facts like fees or dates.\n\n"
            f"School information:\n{knowledge if knowledge else 'No information available yet.'}"
        )
    else:
        # Fallback for messages we can't match to a specific school
        # (e.g. phone_number_id not yet configured in our database).
        system_prompt = SYSTEM_PROMPT

    headers = {
        "Authorization": f"Bearer {settings.GROQ_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": 0.5,
        "max_tokens": 300,
    }

    try:
        response = httpx.post(GROQ_API_URL, headers=headers, json=payload, timeout=15)
        response.raise_for_status()
        data = response.json()
        reply = data["choices"][0]["message"]["content"]
        logger.info(f"Groq generated reply: {reply!r}")
        return reply.strip()
    except Exception as e:
        logger.error(f"Groq request failed: {e}")
        return (
            "Sorry, I'm having trouble responding right now. "
            "Please try again shortly, or contact the school office directly."
        )
