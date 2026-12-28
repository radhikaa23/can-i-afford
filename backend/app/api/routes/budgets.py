from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.database.connection import get_db
from app.models.budget import Budget
from app.schemas.budget import BudgetCreate, BudgetRead, BudgetUpdate


router = APIRouter(prefix="/budgets", tags=["budgets"])


@router.get("", response_model=list[BudgetRead])
def list_budgets(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
):
    return (
        db.query(Budget)
        .filter(Budget.user_id == current_user["id"])
        .order_by(Budget.start_date.desc(), Budget.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.post("", response_model=BudgetRead, status_code=status.HTTP_201_CREATED)
def create_budget(
    payload: BudgetCreate,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    budget = Budget(user_id=current_user["id"], **payload.model_dump())
    db.add(budget)
    db.commit()
    db.refresh(budget)
    return budget


def _get_owned_budget(db: Session, budget_id: UUID, user_id: UUID) -> Budget:
    budget = db.query(Budget).filter(Budget.id == budget_id, Budget.user_id == user_id).first()
    if budget is None:
        raise HTTPException(status_code=404, detail="Budget not found.")
    return budget


@router.get("/{budget_id}", response_model=BudgetRead)
def get_budget(
    budget_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_owned_budget(db, budget_id, current_user["id"])


@router.put("/{budget_id}", response_model=BudgetRead)
@router.patch("/{budget_id}", response_model=BudgetRead, include_in_schema=False)
def update_budget(
    budget_id: UUID,
    payload: BudgetUpdate,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    budget = _get_owned_budget(db, budget_id, current_user["id"])
    values = payload.model_dump(exclude_unset=True)
    start_date = values.get("start_date", budget.start_date)
    end_date = values.get("end_date", budget.end_date)
    if start_date is not None and end_date is not None and end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date must be on or after start_date.")
    for field, value in values.items():
        setattr(budget, field, value)
    db.commit()
    db.refresh(budget)
    return budget


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(
    budget_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    budget = _get_owned_budget(db, budget_id, current_user["id"])
    db.delete(budget)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
