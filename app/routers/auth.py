from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.deps import DB, Admin, CurrentUser
from app.models import User
from app.schemas import LoginIn, TokenOut, UserIn, UserOut
from app.security import create_token, hash_password, verify_password

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, db: DB):
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if not verify_password(body.password, u.password_hash if u else None):
        raise HTTPException(401, "Invalid credentials")
    return TokenOut(access_token=create_token(u.id, u.role))


@router.get("/auth/me", response_model=UserOut)
def me(user: CurrentUser):
    return user


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: UserIn, db: DB, _: Admin):
    u = User(email=body.email.lower(), password_hash=hash_password(body.password), role=body.role)
    db.add(u)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Email already registered") from None
    return u


@router.get("/users", response_model=list[UserOut])
def list_users(db: DB, _: Admin):
    return db.scalars(select(User).order_by(User.id)).all()
