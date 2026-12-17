"""Authentication (signed bearer tokens) and role-based access control.

Tokens are HMAC-SHA256 signed `user_id.expiry` strings: no external JWT
library is needed. Passwords use PBKDF2-SHA256 with a random salt.
"""
import base64
import hashlib
import hmac
import json
import os
import time

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import Role, User

PBKDF2_ROUNDS = 120_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, rounds, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds))
    return hmac.compare_digest(digest.hex(), digest_hex)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_token(user: User) -> str:
    payload = {"uid": user.id, "role": user.role, "exp": int(time.time()) + settings.token_ttl_hours * 3600}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(settings.secret_key.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def decode_token(token: str) -> dict:
    try:
        body, sig = token.split(".")
    except ValueError as exc:
        raise HTTPException(401, "Malformed token") from exc
    expected = _b64(hmac.new(settings.secret_key.encode(), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(401, "Invalid token signature")
    payload = json.loads(_unb64(body))
    if payload.get("exp", 0) < time.time():
        raise HTTPException(401, "Token expired")
    return payload


def current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Missing bearer token")
    payload = decode_token(authorization.split(" ", 1)[1])
    user = db.get(User, payload["uid"])
    if not user or not user.active:
        raise HTTPException(401, "Unknown or inactive user")
    return user


def require_roles(*roles: str):
    """Dependency factory: only users whose role is in `roles` may proceed."""
    def checker(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, f"Role '{user.role}' is not allowed to perform this action "
                                     f"(requires one of: {', '.join(roles)})")
        return user
    return checker


# Permission matrix used by the UI and by the agent to decide who may approve what.
PERMISSIONS: dict[str, tuple[str, ...]] = {
    "request.create": Role.ALL,
    "request.update_status": Role.ALL,
    "request.assign_owner": (Role.ADMIN, Role.ENGINEER),
    "investigation.authorise_sandbox_patch": (Role.ADMIN, Role.ENGINEER),
    "pull_request.review": (Role.ADMIN, Role.ENGINEER),
    "prd.edit": Role.ALL,
    "prd.approve": (Role.ADMIN, Role.BUSINESS),
    "conflict.resolve": (Role.ADMIN,),
    "task.update": (Role.ADMIN, Role.ENGINEER),
    "knowledge.edit": (Role.ADMIN, Role.ENGINEER),
    "audit.view": (Role.ADMIN, Role.ENGINEER),
    "admin.settings": (Role.ADMIN,),
    "admin.users": (Role.ADMIN,),
    "production.write": (),  # nobody, including the agent: there is no production integration
}


def can(user: User, permission: str) -> bool:
    return user.role in PERMISSIONS.get(permission, ())


def require_permission(permission: str):
    def checker(user: User = Depends(current_user)) -> User:
        if not can(user, permission):
            raise HTTPException(403, f"Permission '{permission}' denied for role '{user.role}'")
        return user
    return checker
