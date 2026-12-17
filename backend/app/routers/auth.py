from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, serializers
from ..db import get_db
from ..models import User
from ..security import PERMISSIONS, create_token, current_user, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalars(select(User).where(User.email == body.email.strip().lower())).first()
    if not user or not user.active or not verify_password(body.password, user.password_hash):
        audit.log(db, category="auth", action="login_failed", actor="system", detail=f"Failed login for {body.email}")
        db.commit()
        raise HTTPException(401, "Invalid email or password")
    audit.log(db, category="auth", action="login", actor=user, detail="Signed in")
    db.commit()
    return {"token": create_token(user), "user": serializers.user(user), "permissions": _perms(user)}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"user": serializers.user(user), "permissions": _perms(user)}


@router.get("/demo-users")
def demo_users(db: Session = Depends(get_db)):
    """Public list of demo accounts for the login page (demo mode only)."""
    return [serializers.user(u) for u in db.scalars(select(User).where(User.active.is_(True)).order_by(User.id))]


def _perms(user: User) -> list[str]:
    return sorted(p for p, roles in PERMISSIONS.items() if user.role in roles)
