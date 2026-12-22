from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Item, User
from app.schemas import ItemCreate, ItemUpdate, ItemResponse, ItemListResponse
from app.deps import get_current_user
from app.exceptions import NotFoundError, ForbiddenError

router = APIRouter(prefix="/items", tags=["Items CRUD"])

def _get_item_or_404(db: Session, item_id: int) -> Item:
    item = db.query(Item).filter(Item.id == item_id).first()
    if not item:
        raise NotFoundError(f"Item with id {item_id} not found")
    return item

def _verify_owner(item: Item, current_user: User) -> None:
    if item.owner_id != current_user.id:
        raise ForbiddenError("You do not have permission to modify or access this item")

@router.post("", response_model=ItemResponse, status_code=status.HTTP_201_CREATED)
def create_item(
    payload: ItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = Item(
        title=payload.title.strip(),
        description=payload.description.strip() if payload.description else None,
        completed=payload.completed,
        owner_id=current_user.id,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item

@router.get("", response_model=ItemListResponse)
def list_items(
    completed: Optional[bool] = Query(default=None),
    search: Optional[str] = Query(default=None, min_length=1, max_length=150),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Item).filter(Item.owner_id == current_user.id)

    if completed is not None:
        query = query.filter(Item.completed == completed)

    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(Item.title.ilike(pattern))

    total = query.count()
    items = query.order_by(Item.id.desc()).offset(offset).limit(limit).all()

    return ItemListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=items,
    )

@router.get("/{item_id}", response_model=ItemResponse)
def get_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = _get_item_or_404(db, item_id)
    _verify_owner(item, current_user)
    return item

@router.patch("/{item_id}", response_model=ItemResponse)
def update_item(
    item_id: int,
    payload: ItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = _get_item_or_404(db, item_id)
    _verify_owner(item, current_user)

    update_data = payload.model_dump(exclude_unset=True)
    if "title" in update_data and update_data["title"] is not None:
        update_data["title"] = update_data["title"].strip()
    if "description" in update_data and update_data["description"] is not None:
        update_data["description"] = update_data["description"].strip()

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
    item = _get_item_or_404(db, item_id)
    _verify_owner(item, current_user)
    db.delete(item)
    db.commit()
    return None
