from fastapi import APIRouter, Depends

from app.core.auth import CurrentUser, get_current_user


router = APIRouter()


@router.get("/protected")
def protected(current_user: CurrentUser = Depends(get_current_user)) -> dict[str, object]:
    return {"authenticated": True, "user": current_user}
