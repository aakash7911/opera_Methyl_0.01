from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.exceptions import AppException, ForbiddenException, NotFoundException
from app.models import Item, User
from app.schemas import ItemCreate, ItemResponse, ItemUpdate

router = APIRouter(prefix="/items", tags=["Items CRUD"])

@router.post("", response_model=ItemResponse, status_code=status.HTTP_201_CREATED)
def create_item(
    payload: ItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Item:
    item = Item(
        title=payload.title.strip(),
        description=payload.description,
        is_completed=payload.is_completed,
        owner_id=current_user.id,
    )
    try:
        db.add(item)
        db.commit()
        db.refresh(item)
        return item
    except SQLAlchemyError as exc:
        db.rollback()
        raise AppException("Failed to create item", status_code=500, error_code="db_error") from exc

@router.get("", response_model=list[ItemResponse])
def list_items(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    completed: bool | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Item]:
    stmt = select(Item).where(Item.owner_id == current_user.id)
    if completed is not None:
        stmt = stmt.where(Item.is_completed == completed)
    stmt = stmt.order_by(Item.id.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt).all())

@router.get("/{item_id}", response_model=ItemResponse)
def get_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Item:
    item = db.scalar(select(Item).where(Item.id == item_id))
    if not item:
        raise NotFoundException(f"Item with id {item_id} not found")
    if item.owner_id != current_user.id:
        raise ForbiddenException("You do not own this item")
    return item

@router.patch("/{item_id}", response_model=ItemResponse)
def update_item(
    item_id: int,
    payload: ItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Item:
    item = db.scalar(select(Item).where(Item.id == item_id))
    if not item:
        raise NotFoundException(f"Item with id {item_id} not found")
    if item.owner_id != current_user.id:
        raise ForbiddenException("You do not own this item")

    updates = payload.model_dump(exclude_unset=True)
    if "title" in updates and updates["title"] is not None:
        updates["title"] = updates["title"].strip()

    for field, value in updates.items():
        setattr(item, field, value)

    try:
        db.commit()
        db.refresh(item)
        return item
    except SQLAlchemyError as exc:
        db.rollback()
        raise AppException("Failed to update item", status_code=500, error_code="db_error") from exc

@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    item = db.scalar(select(Item).where(Item.id == item_id))
    if not item:
        raise NotFoundException(f"Item with id {item_id} not found")
    if item.owner_id != current_user.id:
        raise ForbiddenException("You do not own this item")

    try:
        db.delete(item)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise AppException("Failed to delete item", status_code=500, error_code="db_error") from exc
