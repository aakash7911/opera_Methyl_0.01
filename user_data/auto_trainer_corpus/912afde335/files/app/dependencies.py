from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.exceptions import UnauthorizedException
from app.models import User
from app.security import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    subject = decode_access_token(token)
    if not subject:
        raise UnauthorizedException("Invalid or expired authentication token")

    try:
        user_id = int(subject)
    except ValueError:
        raise UnauthorizedException("Invalid token subject")

    user = db.scalar(select(User).where(User.id == user_id))
    if not user:
        raise UnauthorizedException("User account not found")
    if not user.is_active:
        raise UnauthorizedException("User account is inactive")

    return user
