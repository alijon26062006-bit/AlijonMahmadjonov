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


def staff_no_2fa(user: User = Depends(current_user)) -> User:
    """Admin or operator — even before two-factor login is set up (used only by the 2FA setup screens)."""
    if not user.is_staff:
        raise HTTPException(403, "Только для сотрудников")
    return user


def _need_2fa(user: User) -> None:
    from .config import get_settings
    if get_settings().staff_2fa_required and not user.totp_enabled:
        raise HTTPException(403, detail={"code": "2fa_setup_required",
                                         "message": "Сначала включите двухфакторный вход в админ-панели"})


def staff_user(user: User = Depends(staff_no_2fa)) -> User:
    """Admin or operator: sees clients and orders, answers tickets."""
    _need_2fa(user)
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    """Admin only: money, settings, requisites, exports."""
    if user.role != "admin":
        raise HTTPException(403, "Только для администратора")
    _need_2fa(user)
    return user


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """The logged-in user if there is one (used to show personal prices), else None."""
    user = session_user(request, db)
    return user if user is not None and not user.is_blocked else None
