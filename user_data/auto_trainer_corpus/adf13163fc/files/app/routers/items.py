from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.exceptions import ForbiddenException, NotFoundException
from app.models import Item, User
from app.schemas import ErrorResponse, ItemCreate, ItemResponse, ItemUpdate

router = APIRouter(prefix="/items", tags=["Items"])

@router.post(
    "",
    response_model=ItemResponse,
    status_code=status.HTTP_201_CREATED,
    responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def create_item(
    payload: ItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = Item(
        title=payload.title.strip(),
        description=payload.description,
        completed=payload.completed,
        owner_id=current_user.id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item

@router.get(
    "",
    response_model=list[ItemResponse],
    responses={401: {"model": ErrorResponse}},
)
def list_items(
    completed: Optional[bool] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Item).filter(Item.owner_id == current_user.id)
    if completed is not None:
        query = query.filter(Item.completed == completed)
    return query.order_by(Item.id.desc()).offset(skip).limit(limit).all()

@router.get(
    "/{item_id}",
    response_model=ItemResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def get_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise NotFoundException(f"Item {item_id} not found")
    if item.owner_id != current_user.id:
        raise ForbiddenException("You do not have access to this item")
    return item

@router.patch(
    "/{item_id}",
    response_model=ItemResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def update_item(
    item_id: int,
    payload: ItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise NotFoundException(f"Item {item_id} not found")
    if item.owner_id != current_user.id:
        raise ForbiddenException("You do not have permission to modify this item")

    updates = payload.model_dump(exclude_unset=True)
    if "title" in updates and updates["title"] is not None:
        updates["title"] = updates["title"].strip()

    for field, value in updates.items():
        setattr(item, field, value)

    db.commit()
    db.refresh(item)
    return item

@router.delete(
    "/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def delete_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise NotFoundException(f"Item {item_id} not found")
    if item.owner_id != current_user.id:
        raise ForbiddenException("You do not have permission to delete this item")

    db.delete(item)
    db.commit()
    return None
