from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.database.connection import get_db
from app.models.alert import Alert
from app.schemas.alert import AlertRead, AlertReadUpdate


router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertRead])
def list_alerts(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    unread_only: bool = False,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
):
    query = db.query(Alert).filter(Alert.user_id == current_user["id"])
    if unread_only:
        query = query.filter(Alert.is_read.is_(False))
    return query.order_by(Alert.created_at.desc()).offset(offset).limit(limit).all()


@router.patch("/{alert_id}", response_model=AlertRead)
def update_alert_read_status(
    alert_id: UUID,
    payload: AlertReadUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = (
        db.query(Alert)
        .filter(Alert.id == alert_id, Alert.user_id == current_user["id"])
        .first()
    )
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found.")
    alert.is_read = payload.is_read
    db.commit()
    db.refresh(alert)
    return alert


@router.delete("/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_alert(
    alert_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = (
        db.query(Alert)
        .filter(Alert.id == alert_id, Alert.user_id == current_user["id"])
        .first()
    )
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found.")
    db.delete(alert)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
