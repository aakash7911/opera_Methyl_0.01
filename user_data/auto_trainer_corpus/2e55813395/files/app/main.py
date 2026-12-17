import sqlite3
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import db_session, init_db
from app.models import (
    ItemCreate,
    ItemResponse,
    ItemUpdate,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.security import create_access_token, get_current_user, hash_password, verify_password

@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield

app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)

def _row_to_item(row: sqlite3.Row) -> ItemResponse:
    return ItemResponse(
        id=row["id"],
        owner_id=row["owner_id"],
        title=row["title"],
        description=row["description"],
        is_completed=bool(row["is_completed"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.status_code,
                "message": exc.detail,
                "path": str(request.url.path),
            }
        },
        headers=exc.headers,
    )

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    errors = [
        {
            "field": ".".join(str(loc) for loc in err.get("loc", [])),
            "message": err.get("msg", "Invalid input"),
        }
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": {
                "code": 422,
                "message": "Validation failed",
                "path": str(request.url.path),
                "details": errors,
            }
        },
    )

@app.exception_handler(sqlite3.Error)
async def sqlite_exception_handler(request: Request, exc: sqlite3.Error) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": {
                "code": 500,
                "message": "Database error occurred",
                "path": str(request.url.path),
            }
        },
    )

@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}

@app.post("/auth/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest) -> UserResponse:
    normalized_email = payload.email.strip().lower()
    pw_hash = hash_password(payload.password)

    try:
        with db_session() as conn:
            cursor = conn.execute(
                """
                INSERT INTO users (email, full_name, password_hash)
                VALUES (?, ?, ?)
                """,
                (normalized_email, payload.full_name.strip(), pw_hash),
            )
            user_id = cursor.lastrowid
            row = conn.execute(
                "SELECT id, email, full_name, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        ) from exc

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to load created user",
        )
    return UserResponse(**dict(row))

@app.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest) -> TokenResponse:
    normalized_email = payload.email.strip().lower()
    with db_session() as conn:
        row = conn.execute(
            "SELECT id, password_hash FROM users WHERE email = ?",
            (normalized_email,),
        ).fetchone()

    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(subject=str(row["id"]))
    return TokenResponse(
        access_token=token,
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
    )

@app.get("/auth/me", response_model=UserResponse)
def get_me(current_user: dict[str, Any] = Depends(get_current_user)) -> UserResponse:
    return UserResponse(**current_user)

@app.post("/items", response_model=ItemResponse, status_code=status.HTTP_201_CREATED)
def create_item(
    payload: ItemCreate,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ItemResponse:
    with db_session() as conn:
        cursor = conn.execute(
            """
            INSERT INTO items (owner_id, title, description, is_completed)
            VALUES (?, ?, ?, ?)
            """,
            (
                current_user["id"],
                payload.title.strip(),
                payload.description.strip(),
                int(payload.is_completed),
            ),
        )
        item_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to load created item",
        )
    return _row_to_item(row)

@app.get("/items", response_model=list[ItemResponse])
def list_items(
    completed: bool | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> list[ItemResponse]:
    query = "SELECT * FROM items WHERE owner_id = ?"
    params: list[Any] = [current_user["id"]]

    if completed is not None:
        query += " AND is_completed = ?"
        params.append(int(completed))

    query += " ORDER BY id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    with db_session() as conn:
        rows = conn.execute(query, params).fetchall()

    return [_row_to_item(row) for row in rows]

@app.get("/items/{item_id}", response_model=ItemResponse)
def get_item(
    item_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ItemResponse:
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM items WHERE id = ? AND owner_id = ?",
            (item_id, current_user["id"]),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Item not found",
        )
    return _row_to_item(row)

@app.patch("/items/{item_id}", response_model=ItemResponse)
def update_item(
    item_id: int,
    payload: ItemUpdate,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> ItemResponse:
    updates: list[str] = []
    params: list[Any] = []

    if payload.title is not None:
        updates.append("title = ?")
        params.append(payload.title.strip())
    if payload.description is not None:
        updates.append("description = ?")
        params.append(payload.description.strip())
    if payload.is_completed is not None:
        updates.append("is_completed = ?")
        params.append(int(payload.is_completed))

    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No fields provided for update",
        )

    updates.append("updated_at = datetime('now')")
    params.extend([item_id, current_user["id"]])

    with db_session() as conn:
        cursor = conn.execute(
            f"UPDATE items SET {', '.join(updates)} WHERE id = ? AND owner_id = ?",
            params,
        )
        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Item not found",
            )
        row = conn.execute(
            "SELECT * FROM items WHERE id = ? AND owner_id = ?",
            (item_id, current_user["id"]),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Item not found",
        )
    return _row_to_item(row)

@app.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    item_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> None:
    with db_session() as conn:
        cursor = conn.execute(
            "DELETE FROM items WHERE id = ? AND owner_id = ?",
            (item_id, current_user["id"]),
        )
        if cursor.rowcount == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Item not found",
            )
