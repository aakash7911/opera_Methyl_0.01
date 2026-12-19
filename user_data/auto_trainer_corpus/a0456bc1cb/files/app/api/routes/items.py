from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.models import Item, User
from app.schemas.schemas import ItemCreate, ItemResponse, ItemUpdate

router = APIRouter(prefix="/items", tags=["Items CRUD"])

def _get_user_item_or_404(db: Session, item_id: int, user_id: int) -> Item:
    item = db.query(Item).filter(Item.id == item_id).first()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")
    if item.owner_id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to access this item")
    return item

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
    try:
        db.commit()
        db.refresh(item)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to create item")
    return item

@router.get("", response_model=list[ItemResponse])
def list_items(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    completed: bool | None = Query(default=None),
    q: str | None = Query(default=None, min_length=1, max_length=150),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Item).filter(Item.owner_id == current_user.id)
    if completed is not None:
        query = query.filter(Item.completed == completed)
    if q:
        query = query.filter(Item.title.ilike(f"%{q.strip()}%"))
    return query.order_by(Item.id.desc()).offset(skip).limit(limit).all()

@router.get("/{item_id}", response_model=ItemResponse)
def get_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _get_user_item_or_404(db=db, item_id=item_id, user_id=current_user.id)

@router.put("/{item_id}", response_model=ItemResponse)
def replace_item(
    item_id: int,
    payload: ItemCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = _get_user_item_or_404(db=db, item_id=item_id, user_id=current_user.id)
    item.title = payload.title.strip()
    item.description = payload.description.strip() if payload.description else None
    item.completed = payload.completed
    try:
        db.commit()
        db.refresh(item)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to update item")
    return item

@router.patch("/{item_id}", response_model=ItemResponse)
def patch_item(
    item_id: int,
    payload: ItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = _get_user_item_or_404(db=db, item_id=item_id, user_id=current_user.id)
    update_data = payload.model_dump(exclude_unset=True)

    if "title" in update_data and update_data["title"] is not None:
        item.title = update_data["title"].strip()
    if "description" in update_data:
        item.description = update_data["description"].strip() if update_data["description"] else None
    if "completed" in update_data and update_data["completed"] is not None:
        item.completed = update_data["completed"]

    try:
        db.commit()
        db.refresh(item)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to patch item")
    return item

@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    item = _get_user_item_or_404(db=db, item_id=item_id, user_id=current_user.id)
    try:
        db.delete(item)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to delete item")
    return None
