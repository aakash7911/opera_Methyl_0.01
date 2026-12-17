from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.exceptions import AppError, ForbiddenError, NotFoundError
from app.models import Item, User
from app.schemas import ItemCreate, ItemResponse, ItemUpdate

router = APIRouter(prefix="/items", tags=["Items CRUD"])

@router.post("", response_model=ItemResponse, status_code=status.HTTP_201_CREATED)
def create_item(
    item_in: ItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Item:
    item = Item(
        title=item_in.title.strip(),
        description=item_in.description,
        is_completed=item_in.is_completed,
        owner_id=current_user.id,
    )
    db.add(item)
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise AppError("Failed to create item", status_code=500, code="DATABASE_ERROR") from exc

    db.refresh(item)
    return item

@router.get("", response_model=list[ItemResponse])
def list_items(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    is_completed: bool | None = Query(default=None),
    q: str | None = Query(default=None, min_length=1, max_length=150),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Item]:
    query = db.query(Item).filter(Item.owner_id == current_user.id)
    if is_completed is not None:
        query = query.filter(Item.is_completed == is_completed)
    if q:
        query = query.filter(Item.title.ilike(f"%{q.strip()}%"))

    return query.order_by(Item.id.desc()).offset(skip).limit(limit).all()

@router.get("/{item_id}", response_model=ItemResponse)
def get_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Item:
    item = db.query(Item).filter(Item.id == item_id).first()
    if item is None:
        raise NotFoundError(f"Item with id {item_id} was not found")
    if item.owner_id != current_user.id:
        raise ForbiddenError("You do not have access to this item")
    return item

@router.patch("/{item_id}", response_model=ItemResponse)
def update_item(
    item_id: int,
    item_in: ItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Item:
    item = db.query(Item).filter(Item.id == item_id).first()
    if item is None:
        raise NotFoundError(f"Item with id {item_id} was not found")
    if item.owner_id != current_user.id:
        raise ForbiddenError("You do not have permission to update this item")

    update_data = item_in.model_dump(exclude_unset=True)
    if "title" in update_data and update_data["title"] is not None:
        update_data["title"] = update_data["title"].strip()

    for field, value in update_data.items():
        setattr(item, field, value)

    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise AppError("Failed to update item", status_code=500, code="DATABASE_ERROR") from exc

    db.refresh(item)
    return item

@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    item = db.query(Item).filter(Item.id == item_id).first()
    if item is None:
        raise NotFoundError(f"Item with id {item_id} was not found")
    if item.owner_id != current_user.id:
        raise ForbiddenError("You do not have permission to delete this item")

    try:
        db.delete(item)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise AppError("Failed to delete item", status_code=500, code="DATABASE_ERROR") from exc
