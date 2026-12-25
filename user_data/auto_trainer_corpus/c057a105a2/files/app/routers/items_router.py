from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Item, User
from app.schemas import ItemCreate, ItemResponse, ItemUpdate

router = APIRouter(prefix="/items", tags=["Items CRUD"])

def _get_owned_item_or_404(db: Session, item_id: int, user_id: int) -> Item:
    item = db.query(Item).filter(Item.id == item_id).first()
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Item with id {item_id} not found",
        )
    if item.owner_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access or modify this item",
        )
    return item

@router.post("", response_model=ItemResponse, status_code=status.HTTP_201_CREATED)
def create_item(
    item_in: ItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    new_item = Item(
        title=item_in.title,
        description=item_in.description,
        is_completed=item_in.is_completed,
        owner_id=current_user.id,
    )
    db.add(new_item)
    db.commit()
    db.refresh(new_item)
    return new_item

@router.get("", response_model=List[ItemResponse])
def list_items(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    is_completed: Optional[bool] = Query(default=None),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Item).filter(Item.owner_id == current_user.id)

    if is_completed is not None:
        query = query.filter(Item.is_completed == is_completed)

    if search:
        pattern = f"%{search}%"
        query = query.filter((Item.title.ilike(pattern)) | (Item.description.ilike(pattern)))

    items = query.order_by(Item.id.desc()).offset(skip).limit(limit).all()
    return items

@router.get("/{item_id}", response_model=ItemResponse)
def get_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _get_owned_item_or_404(db=db, item_id=item_id, user_id=current_user.id)

@router.put("/{item_id}", response_model=ItemResponse)
def replace_item(
    item_id: int,
    item_in: ItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = _get_owned_item_or_404(db=db, item_id=item_id, user_id=current_user.id)
    item.title = item_in.title
    item.description = item_in.description
    item.is_completed = item_in.is_completed
    db.commit()
    db.refresh(item)
    return item

@router.patch("/{item_id}", response_model=ItemResponse)
def update_item(
    item_id: int,
    item_in: ItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = _get_owned_item_or_404(db=db, item_id=item_id, user_id=current_user.id)
    update_data = item_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(item, field, value)
    db.commit()
    db.refresh(item)
    return item

@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = _get_owned_item_or_404(db=db, item_id=item_id, user_id=current_user.id)
    db.delete(item)
    db.commit()
    return None
