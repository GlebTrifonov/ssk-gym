import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database import DbSession
from app.models import LoginSession, User, UserRole

SESSION_COOKIE = "session"
SESSION_LIFETIME = timedelta(hours=12)

hasher = PasswordHasher()
# Checked when the email is unknown, so that the answer takes the same time
# and does not reveal which emails exist.
UNKNOWN_USER_HASH = hasher.hash(secrets.token_urlsafe())


def check_password(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    try:
        hasher.verify(user.password_hash if user else UNKNOWN_USER_HASH, password)
    except VerifyMismatchError:
        return None
    return user if user and user.is_active else None


def start_session(db: Session, user: User) -> str:
    """Save a new session and return its token for the cookie."""
    now = datetime.now(UTC)
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= now))

    token = secrets.token_urlsafe(32)
    db.add(
        LoginSession(
            token_hash=hash_token(token),
            user_id=user.id,
            expires_at=now + SESSION_LIFETIME,
        )
    )
    db.commit()
    return token


def end_session(db: Session, token: str) -> None:
    db.execute(delete(LoginSession).where(LoginSession.token_hash == hash_token(token)))
    db.commit()


def hash_token(token: str) -> str:
    # A fast hash is enough: a random token cannot be guessed, unlike a password.
    return hashlib.sha256(token.encode()).hexdigest()


def get_current_user(request: Request, db: DbSession) -> User:
    """Like login_required in Django."""
    token = request.cookies.get(SESSION_COOKIE, "")
    user = db.scalar(
        select(User)
        .join(LoginSession)
        .where(
            LoginSession.token_hash == hash_token(token),
            LoginSession.expires_at > datetime.now(UTC),
            User.is_active,
        )
    )
    if user is None:
        raise HTTPException(303, headers={"Location": "/admin/login"})
    return user


def get_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(403, "Недостаточно прав")
    return user


AdminUser = Annotated[User, Depends(get_admin)]
