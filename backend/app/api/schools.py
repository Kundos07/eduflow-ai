"""
School management routes.

Currently just the invite flow, but this file will grow to hold
school profile updates, settings, etc. as we build more of the PRD.
"""

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import get_current_user, CurrentUser
from app.db.supabase_client import supabase
from app.schemas.invite import InviteRequest, InviteResponse
from app.schemas.school import CreateSchoolRequest, CreateSchoolResponse
from app.schemas.knowledge import CreateKnowledgeEntryRequest, KnowledgeEntryResponse

router = APIRouter(prefix="/schools", tags=["schools"])


@router.post("", response_model=CreateSchoolResponse)
def create_school(
    payload: CreateSchoolRequest,
    current_user: CurrentUser = Depends(get_current_user),
):
    # Only the SaaS owner (super_admin) can onboard new schools.
    # school_admins manage their own school, not create new ones.
    if current_user.role != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only super admins can create new schools.",
        )

    try:
        result = supabase.table("schools").insert({"name": payload.name}).execute()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create school: {str(e)}",
        )

    new_school = result.data[0]
    return CreateSchoolResponse(id=new_school["id"], name=new_school["name"])


@router.post("/{school_id}/invite", response_model=InviteResponse)
def invite_user(
    school_id: str,
    payload: InviteRequest,
    current_user: CurrentUser = Depends(get_current_user),
):
    # --- Permission check 1: role must be allowed to invite at all ---
    if current_user.role not in ("school_admin", "super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only school admins or super admins can invite users.",
        )

    # --- Permission check 2: school_admins can only invite into THEIR OWN school ---
    # super_admins are exempt from this check — they manage all schools.
    if current_user.role == "school_admin" and current_user.school_id != school_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only invite users into your own school.",
        )

    # --- Step 1: create/invite the user via Supabase's Admin API ---
    # This uses the service_role key (via our supabase_client) which is
    # required for admin-level user creation.
    try:
        invite_result = supabase.auth.admin.invite_user_by_email(payload.email)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to invite user: {str(e)}",
        )

    new_user_id = invite_result.user.id

    # --- Step 2: set school_id + role in app_metadata (lands on their JWT) ---
    try:
        supabase.auth.admin.update_user_by_id(
            new_user_id,
            {"app_metadata": {"school_id": school_id, "role": payload.role}},
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"User was invited but role assignment failed: {str(e)}",
        )

    # --- Step 3: create their profile row ---
    try:
        supabase.table("profiles").insert(
            {
                "id": new_user_id,
                "full_name": payload.full_name,
                "school_id": school_id,
            }
        ).execute()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"User was invited but profile creation failed: {str(e)}",
        )

    return InviteResponse(
        user_id=new_user_id,
        email=payload.email,
        school_id=school_id,
        role=payload.role,
    )


def _check_school_access(current_user: CurrentUser, school_id: str):
    """
    Shared permission check reused by every school-scoped endpoint:
    must be staff of THIS school (or a super_admin managing any school).
    Kept as one function so the rule is defined once, not copy-pasted
    into every new endpoint we add.
    """
    if current_user.role == "super_admin":
        return
    if current_user.role in ("school_admin", "teacher", "admission_officer") and current_user.school_id == school_id:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You don't have access to manage this school's knowledge base.",
    )


@router.post("/{school_id}/knowledge-base", response_model=KnowledgeEntryResponse)
def add_knowledge_entry(
    school_id: str,
    payload: CreateKnowledgeEntryRequest,
    current_user: CurrentUser = Depends(get_current_user),
):
    _check_school_access(current_user, school_id)

    try:
        result = (
            supabase.table("knowledge_base")
            .insert({"school_id": school_id, "title": payload.title, "content": payload.content})
            .execute()
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to add knowledge base entry: {str(e)}",
        )

    entry = result.data[0]
    return KnowledgeEntryResponse(
        id=entry["id"], school_id=entry["school_id"], title=entry["title"], content=entry["content"]
    )


@router.get("/{school_id}/knowledge-base", response_model=list[KnowledgeEntryResponse])
def list_knowledge_entries(
    school_id: str,
    current_user: CurrentUser = Depends(get_current_user),
):
    _check_school_access(current_user, school_id)

    result = (
        supabase.table("knowledge_base")
        .select("id, school_id, title, content")
        .eq("school_id", school_id)
        .execute()
    )
    return [KnowledgeEntryResponse(**row) for row in result.data]
