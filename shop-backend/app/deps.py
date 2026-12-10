from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .db import get_db
from .models import User
from .security import COOKIE_NAME, read_token


def session_user(request: Request, db: Session) -> User | None:
    token = request.cookies.get(COOKIE_NAME)
    t = read_token(token) if token else None
    if t is None:
        return None
    user = db.get(User, t[0])
    if user is None or (user.session_version or 0) != t[1]:
        return None  # password was changed: old sessions are logged out
    return user


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    user = session_user(request, db)
    if user is None:
        raise HTTPException(401, "Войдите в аккаунт")
    if user.is_blocked:
        raise HTTPException(403, "Аккаунт заблокирован. Напишите в поддержку.")
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Только для администратора")
    return user


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """The logged-in user if there is one (used to show personal prices), else None."""
    user = session_user(request, db)
    return user if user is not None and not user.is_blocked else None
