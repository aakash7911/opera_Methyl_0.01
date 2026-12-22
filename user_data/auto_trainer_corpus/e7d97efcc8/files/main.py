import secrets
from typing import Dict
from fastapi import Cookie, Depends, FastAPI, HTTPException, Response, status
from passlib.context import CryptContext
from pydantic import BaseModel

app = FastAPI()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Demo in-memory stores (production mein database aur Redis use karein)
USERS_DB: Dict[str, str] = {
    "akash": pwd_context.hash("StrongPass#123")
}
SESSIONS_DB: Dict[str, str] = {}
COOKIE_NAME = "session_id"

class LoginRequest(BaseModel):
    username: str
    password: str

@app.post("/login")
def login(payload: LoginRequest, response: Response):
    stored_hash = USERS_DB.get(payload.username)
    if not stored_hash or not pwd_context.verify(payload.password, stored_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    session_id = secrets.token_urlsafe(32)
    SESSIONS_DB[session_id] = payload.username

    response.set_cookie(
        key=COOKIE_NAME,
        value=session_id,
        httponly=True,
        samesite="lax",
        # Production HTTPS par secure=True set karein:
        secure=False,
        max_age=3600,
    )
    return {"message": "Logged in successfully"}

def get_current_user(session_id: str | None = Cookie(default=None)) -> str:
    if not session_id or session_id not in SESSIONS_DB:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalid or expired",
        )
    return SESSIONS_DB[session_id]

@app.get("/profile")
def read_profile(current_user: str = Depends(get_current_user)):
    return {"user": current_user, "status": "verified"}

@app.post("/logout")
def logout(response: Response, session_id: str | None = Cookie(default=None)):
    if session_id and session_id in SESSIONS_DB:
        del SESSIONS_DB[session_id]
    response.delete_cookie(key=COOKIE_NAME)
    return {"message": "Logged out"}
