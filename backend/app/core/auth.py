"""
JWT verification dependency.

Every protected endpoint will depend on `get_current_user`. It:
  1. Pulls the "Authorization: Bearer <token>" header
  2. Verifies the token's signature using Supabase's public JWKS key
     (Supabase now signs tokens with ES256 asymmetric keys, not the
     old shared HS256 secret — see note below)
  3. Returns the decoded claims (user_id, school_id, role, etc.)

If verification fails for any reason, we raise 401 immediately.
This is the ONE place JWT trust decisions are made — don't duplicate
this logic elsewhere.

WHY JWKS INSTEAD OF A SHARED SECRET:
Newer Supabase projects sign access tokens with ES256 (asymmetric
crypto) instead of the legacy HS256 shared secret. With ES256, there
is no single secret to store — instead, Supabase publishes its PUBLIC
key at a JWKS endpoint, and we use that public key to verify
signatures. We cache the fetched keys in memory so we're not hitting
that endpoint on every single request.
"""

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
import httpx

from app.core.config import settings

bearer_scheme = HTTPBearer()

# Supabase publishes its public verification keys here.
JWKS_URL = f"{settings.SUPABASE_URL}/auth/v1/.well-known/jwks.json"

# Simple in-memory cache so we don't fetch the JWKS on every request.
_jwks_cache: dict = {}


def _get_jwks() -> dict:
    global _jwks_cache
    if not _jwks_cache:
        response = httpx.get(JWKS_URL, timeout=10)
        response.raise_for_status()
        _jwks_cache = response.json()
    return _jwks_cache


def _get_signing_key(token: str) -> dict:
    """Find the specific public key (by 'kid') that matches this token's header."""
    unverified_header = jwt.get_unverified_header(token)
    kid = unverified_header.get("kid")

    jwks = _get_jwks()
    for key in jwks.get("keys", []):
        if key.get("kid") == kid:
            return key

    # Key not found — maybe our cache is stale because Supabase rotated
    # keys. Force one refetch before giving up.
    global _jwks_cache
    _jwks_cache = {}
    jwks = _get_jwks()
    for key in jwks.get("keys", []):
        if key.get("kid") == kid:
            return key

    raise JWTError(f"No matching JWKS key found for kid={kid}")


class CurrentUser:
    def __init__(self, user_id: str, school_id: str | None, role: str, raw_claims: dict):
        self.user_id = user_id
        self.school_id = school_id
        self.role = role
        self.raw_claims = raw_claims


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> CurrentUser:
    token = credentials.credentials

    try:
        signing_key = _get_signing_key(token)
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["ES256"],
            audience="authenticated",
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing subject")

    # school_id and role live in Supabase user_metadata / app_metadata,
    # set when a user is created/invited (we'll build that flow soon).
    app_metadata = claims.get("app_metadata", {})
    school_id = app_metadata.get("school_id")
    role = app_metadata.get("role", "parent")

    return CurrentUser(user_id=user_id, school_id=school_id, role=role, raw_claims=claims)


def require_role(*allowed_roles: str):
    """
    Usage: Depends(require_role("school_admin", "super_admin"))
    Raises 403 if the current user's role isn't in the allowed list.
    """

    def checker(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role}' not permitted for this action",
            )
        return current_user

    return checker