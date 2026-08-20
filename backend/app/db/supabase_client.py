"""
Supabase client used by FastAPI to talk to Postgres.

We use the SERVICE_ROLE key here because FastAPI is our gatekeeper
(see auth.py) — it verifies the user's JWT and enforces school_id
filtering in code. RLS policies still exist in Supabase as a backup
safety net, but this client bypasses them intentionally.

RULE: any function that queries a tenant-scoped table (students,
messages, admissions, etc.) MUST filter by school_id explicitly.
There is no database-level net catching you here.
"""

from supabase import create_client, Client
from app.core.config import settings

supabase: Client = create_client(
    settings.SUPABASE_URL,
    settings.SUPABASE_SERVICE_ROLE_KEY,
)
