import re
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import current_user
from ..audit import user_event
from ..models import LoginEvent, User
from ..security import COOKIE_NAME, hash_password, make_token, make_2fa_ticket, read_2fa_ticket, verify_password
from .. import totp

router = APIRouter(prefix="/api/auth", tags=["auth"])
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")

# simple in-memory limiter: max 5 failed logins per IP+email in 10 minutes
_FAILS: dict[str, deque] = defaultdict(deque)
WINDOW, MAX_FAILS = 600, 5


def _too_many(key: str) -> bool:
    q = _FAILS[key]
    now = time.monotonic()
    while q and now - q[0] > WINDOW:
        q.popleft()
    return len(q) >= MAX_FAILS


class RegisterIn(BaseModel):
    email: EmailStr
    username: str
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def _u(cls, v: str) -> str:
        if not USERNAME_RE.match(v):
            raise ValueError("От 3 до 32 символов: латинские буквы, цифры, точка, дефис, подчёркивание")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: int
    email: str
    username: str
    role: str
    balance: str
    need_2fa: bool = False
    ticket: str | None = None


def user_out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, username=u.username, role=u.role, balance=f"{u.balance:.4f}")


def _set_cookie(resp: Response, user: User) -> None:
    s = get_settings()
    resp.set_cookie(COOKIE_NAME, make_token(user.id, user.session_version or 0), max_age=s.session_days * 86400,
                    httponly=True, secure=s.cookie_secure, samesite="lax", path="/")


def _log_event(db: Session, request: Request, user_id: int, kind: str) -> None:
    ip = request.client.host if request.client else None
    ua = (request.headers.get("user-agent") or "")[:255] or None
    db.add(LoginEvent(user_id=user_id, ip=ip, user_agent=ua, kind=kind))


@router.post("/register", response_model=UserOut, status_code=201)
def register(data: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = data.email.lower()
    exists = db.scalar(select(User).where(or_(func.lower(User.email) == email,
                                               func.lower(User.username) == data.username.lower())))
    if exists:
        raise HTTPException(409, "Эта почта или имя пользователя уже заняты")
    role = "admin" if email in get_settings().admin_email_set else "user"
    user = User(email=email, username=data.username, password_hash=hash_password(data.password), role=role)
    db.add(user)
    db.flush()
    _log_event(db, request, user.id, "register")
    db.commit()
    _set_cookie(response, user)
    return user_out(user)


@router.post("/login", response_model=UserOut, response_model_exclude_none=True)
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """With two-factor login on, the answer is {need_2fa: true, ticket} — send the code to /login/2fa."""
    email = data.email.lower()
    key = f"{request.client.host if request.client else '-'}|{email}"
    if _too_many(key):
        raise HTTPException(429, "Слишком много попыток. Подождите 10 минут.")
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if not user or not verify_password(user.password_hash, data.password):
        _FAILS[key].append(time.monotonic())
        if user:
            user_event(db, request, user.id, "login_failed")
            db.commit()
        raise HTTPException(401, "Неверная почта или пароль")
    if user.is_blocked:
        raise HTTPException(403, "Аккаунт заблокирован. Напишите в поддержку.")
    _FAILS.pop(key, None)
    if user.totp_enabled:
        out = user_out(user)
        return UserOut(id=out.id, email=out.email, username=out.username, role=out.role, balance="0",
                       need_2fa=True, ticket=make_2fa_ticket(user.id, user.session_version or 0))
    _log_event(db, request, user.id, "login")
    db.commit()
    _set_cookie(response, user)
    return user_out(user)


class TwoFactorIn(BaseModel):
    ticket: str = Field(min_length=10, max_length=600)
    code: str = Field(min_length=6, max_length=8)


@router.post("/login/2fa", response_model=UserOut, response_model_exclude_none=True)
def login_2fa(data: TwoFactorIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Second step of the login: the 6-digit code from the authenticator app."""
    t = read_2fa_ticket(data.ticket)
    if t is None:
        raise HTTPException(401, "Время на ввод кода вышло. Войдите заново.")
    key = f"2fa|{t[0]}"
    if _too_many(key):
        raise HTTPException(429, "Слишком много попыток. Подождите 10 минут.")
    user = db.execute(select(User).where(User.id == t[0]).with_for_update()).scalar_one_or_none()
    if user is None or (user.session_version or 0) != t[1] or not user.totp_enabled or user.is_blocked:
        raise HTTPException(401, "Войдите заново.")
    step = totp.verify(user.totp_secret, data.code, user.totp_last_step)
    if step is None:
        _FAILS[key].append(time.monotonic())
        user_event(db, request, user.id, "2fa_failed")
        db.commit()
        raise HTTPException(401, "Неверный код. Проверьте время на телефоне и введите новый код.")
    _FAILS.pop(key, None)
    user.totp_last_step = step
    _log_event(db, request, user.id, "login")
    db.commit()
    _set_cookie(response, user)
    return user_out(user)


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user_out(user)


class PasswordIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/password")
def change_password(data: PasswordIn, request: Request, response: Response, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """Change password. All other devices are logged out; this one stays logged in."""
    key = f"pw|{user.id}"
    if _too_many(key):
        raise HTTPException(429, "Слишком много попыток. Подождите 10 минут.")
    if not verify_password(user.password_hash, data.old_password):
        _FAILS[key].append(time.monotonic())
        raise HTTPException(400, "Текущий пароль неверный")
    if data.old_password == data.new_password:
        raise HTTPException(400, "Новый пароль совпадает со старым")
    user.password_hash = hash_password(data.new_password)
    user.session_version = (user.session_version or 0) + 1
    _log_event(db, request, user.id, "password")
    db.commit()
    _set_cookie(response, user)
    return {"ok": True}


@router.post("/logout-all", status_code=204)
def logout_all(request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.session_version = (user.session_version or 0) + 1
    user_event(db, request, user.id, "logout_all")
    db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")
