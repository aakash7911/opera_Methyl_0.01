from fastapi import Depends, Header
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import User
from app.security import decode_access_token
from app.exceptions import UnauthorizedError, ForbiddenError

def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization:
        raise UnauthorizedError("Missing Authorization header")

    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise UnauthorizedError("Authorization header must be in format: Bearer <token>")

    token = parts[1]
    user_id_str = decode_access_token(token)
    if not user_id_str:
        raise UnauthorizedError("Invalid or expired access token")

    try:
        user_id = int(user_id_str)
    except ValueError:
        raise UnauthorizedError("Malformed token subject")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise UnauthorizedError("User associated with token no longer exists")

    if not user.is_active:
        raise ForbiddenError("User account is inactive")

    return user
