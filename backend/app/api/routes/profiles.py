from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.database.connection import get_db
from app.models.profile import Profile
from app.schemas.profile import ProfileRead, ProfileUpdate


router = APIRouter(prefix="/profiles", tags=["profiles"])
api_router = APIRouter(prefix="/api/profile", tags=["profiles"])


@router.get("/me", response_model=ProfileRead)
def get_my_profile(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(Profile).filter(Profile.user_id == current_user["id"]).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile not found.")
    return profile


@router.put("/me", response_model=ProfileRead)
def upsert_my_profile(
    payload: ProfileUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(Profile).filter(Profile.user_id == current_user["id"]).first()
    values = payload.model_dump()
    values["currency"] = values["currency"].upper()

    if profile is None:
        profile = Profile(user_id=current_user["id"], **values)
        db.add(profile)
    else:
        for field, value in values.items():
            setattr(profile, field, value)

    db.commit()
    db.refresh(profile)
    return profile


@api_router.get("", response_model=ProfileRead)
def get_profile_api(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_my_profile(current_user, db)


@api_router.put("", response_model=ProfileRead)
def update_profile_api(
    payload: ProfileUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return upsert_my_profile(payload, current_user, db)
