from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.models import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    try:
        payload = decode_access_token(token)
        user_id_raw = payload.get("sub")
        if user_id_raw is None:
            raise AppError("Invalid authentication token", status_code=401, code="INVALID_TOKEN")
        user_id = int(user_id_raw)
    except (ValueError, TypeError) as exc:
        raise AppError("Invalid or expired token", status_code=401, code="INVALID_TOKEN") from exc

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise AppError("User not found", status_code=401, code="USER_NOT_FOUND")
    if not user.is_active:
        raise AppError("User account is inactive", status_code=403, code="INACTIVE_USER")
    return user
