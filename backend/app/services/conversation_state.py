"""
Conversation state manager.

WhatsApp messages arrive one at a time, with no memory between them.
To build a multi-step flow (menu -> collect name -> collect age -> ...)
we need to remember, per phone number, "where is this person right
now?" between messages.

We use Redis for this because conversation state is:
  - short-lived (a conversation either finishes or goes stale)
  - simple key-value data (a phone number -> a small JSON blob)
  - not something we need permanent SQL history for (once a lead is
    created, the FINAL data goes into Postgres; the in-progress state
    can just disappear)

Each state entry auto-expires after 30 minutes of inactivity, so an
abandoned conversation doesn't sit around forever.
"""

import json
import redis

from app.core.config import settings

_redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)

STATE_TTL_SECONDS = 30 * 60  # 30 minutes


def _key(phone_number: str) -> str:
    return f"conversation_state:{phone_number}"


def get_state(phone_number: str) -> dict:
    """
    Returns the current conversation state for this phone number, or
    an empty dict if there is none (i.e. this is a fresh conversation).
    """
    raw = _redis_client.get(_key(phone_number))
    if raw is None:
        return {}
    return json.loads(raw)


def set_state(phone_number: str, state: dict) -> None:
    """Overwrites the conversation state for this phone number."""
    _redis_client.set(_key(phone_number), json.dumps(state), ex=STATE_TTL_SECONDS)


def clear_state(phone_number: str) -> None:
    """Removes conversation state entirely — call this once a flow completes."""
    _redis_client.delete(_key(phone_number))
