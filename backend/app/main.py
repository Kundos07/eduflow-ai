import logging

from fastapi import FastAPI, Depends

logging.basicConfig(level=logging.INFO)

from app.core.auth import get_current_user, CurrentUser
from app.api.schools import router as schools_router
from app.api.whatsapp import router as whatsapp_router

app = FastAPI(title="EduFlow AI Backend")
app.include_router(schools_router)
app.include_router(whatsapp_router)


@app.get("/health")
def health():
    """Unprotected — used by Docker/monitoring to check the service is alive."""
    return {"status": "ok"}


@app.get("/me")
def read_current_user(current_user: CurrentUser = Depends(get_current_user)):
    """
    Protected route. Requires a valid Supabase JWT in the
    Authorization header. Proves our auth dependency works end to end.
    """
    return {
        "user_id": current_user.user_id,
        "school_id": current_user.school_id,
        "role": current_user.role,
    }
