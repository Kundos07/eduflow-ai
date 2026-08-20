"""
Request/response shapes for the invite flow.

Why a separate schemas file: FastAPI uses these Pydantic models to
validate incoming JSON automatically. If someone sends a malformed
request (missing email, invalid role), FastAPI rejects it with a
clear 422 error before our endpoint code even runs.
"""

from pydantic import BaseModel, EmailStr
from typing import Literal

# The set of roles a school_admin/super_admin is allowed to invite.
# Deliberately NOT including "super_admin" here — nobody should be able
# to invite a super_admin through this endpoint. That's a manual,
# out-of-band action for safety.
InvitableRole = Literal["school_admin", "teacher", "admission_officer", "parent"]


class InviteRequest(BaseModel):
    email: EmailStr
    role: InvitableRole
    full_name: str | None = None


class InviteResponse(BaseModel):
    user_id: str
    email: EmailStr
    school_id: str
    role: str
