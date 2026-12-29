"""Support requests: the customer writes from the cabinet, the admin answers from the admin panel."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..audit import audit
from ..deps import current_user, staff_user
from ..models import Order, Payment, Ticket, TicketMessage, User
from ..notify import esc, notify
from ..refs import TICKET, find_ref, matches, next_ref

router = APIRouter(prefix="/api/support", tags=["support"])
admin_router = APIRouter(prefix="/api/admin/tickets", tags=["admin"])


def _iso(dt):
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat() if dt else None


def ticket_out(t: Ticket, messages: list[TicketMessage] | None = None, user: User | None = None) -> dict:
    out = {"id": t.id, "number": t.public_id, "topic": t.topic, "order_ref": t.order_ref, "status": t.status,
           "created_at": _iso(t.created_at), "updated_at": _iso(t.updated_at)}
    if messages is not None:
        out["messages"] = [{"id": m.id, "author": m.author, "body": m.body, "created_at": _iso(m.created_at)}
                           for m in messages]
    if user is not None:
        out["user"] = {"id": user.id, "username": user.username, "email": user.email}
    return out


def _clean(v: str) -> str:
    v = v.strip()
    if not v:
        raise ValueError("Напишите сообщение")
    return v


class TicketIn(BaseModel):
    topic: str = Field(min_length=1, max_length=120)
    order_ref: str | None = Field(default=None, max_length=64)
    message: str = Field(min_length=1, max_length=4000)

    clean_text = field_validator("topic", "message")(_clean)

    @field_validator("order_ref")
    @classmethod
    def _ref(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None


class MessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)

    clean_text = field_validator("message")(_clean)


def _messages(db: Session, ticket_id: int) -> list[TicketMessage]:
    return list(db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == ticket_id)
                           .order_by(TicketMessage.id)).all())


def _own(db: Session, user: User, ticket_id: int) -> Ticket:
    t = db.get(Ticket, ticket_id)
    if t is None or t.user_id != user.id:
        raise HTTPException(404, "Обращение не найдено")
    return t


def _own_ref(db: Session, user: User, ref: str | None) -> str | None:
    """«d1» → «D-01» when it is one of this client's orders or top-ups; else as typed."""
    if not ref:
        return None
    for model in (Order, Payment):
        hit = find_ref(db, model, ref, user_id=user.id)
        if hit:
            return hit
    return ref.strip()[:64]


def _alert(user: User, t: Ticket, text: str, first: bool) -> None:
    head = "🆘 Новое обращение" if first else "💬 Ответ клиента"
    notify(f"{head} {esc(t.public_id)} от <b>{esc(user.username)}</b>\nТема: {esc(t.topic)}"
           + (f"\nНомер: {esc(t.order_ref)}" if t.order_ref else "") + f"\n\n{esc(text[:500])}")


@router.get("/tickets")
def my_tickets(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Ticket).where(Ticket.user_id == user.id)
                      .order_by(Ticket.updated_at.desc(), Ticket.id.desc()).limit(100)).all()
    return {"items": [ticket_out(t) for t in rows]}


@router.post("/tickets", status_code=201)
def new_ticket(data: TicketIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    open_n = db.scalar(select(func.count()).select_from(Ticket)
                       .where(Ticket.user_id == user.id, Ticket.status != "closed")) or 0
    if open_n >= get_settings().max_open_tickets_per_user:
        raise HTTPException(429, "У вас много открытых обращений. Дождитесь ответа или закройте старые.")
    now = datetime.now(timezone.utc)
    t = Ticket(public_id=next_ref(db, TICKET), user_id=user.id, topic=data.topic,
               order_ref=_own_ref(db, user, data.order_ref), status="open", created_at=now, updated_at=now)
    db.add(t)
    db.flush()
    db.add(TicketMessage(ticket_id=t.id, author="user", body=data.message, created_at=now))
    db.commit()
    _alert(user, t, data.message, True)
    return ticket_out(t, _messages(db, t.id))


@router.get("/tickets/{ticket_id}")
def my_ticket(ticket_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = _own(db, user, ticket_id)
    return ticket_out(t, _messages(db, t.id))


@router.post("/tickets/{ticket_id}/messages", status_code=201)
def my_reply(ticket_id: int, data: MessageIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = _own(db, user, ticket_id)
    if t.status == "closed":
        raise HTTPException(409, "Обращение закрыто. Создайте новое.")
    # no flooding: at most 10 customer messages in a row without an answer
    last = db.scalars(select(TicketMessage.author).where(TicketMessage.ticket_id == t.id)
                      .order_by(TicketMessage.id.desc()).limit(10)).all()
    if len(last) == 10 and all(a == "user" for a in last):
        raise HTTPException(429, "Дождитесь ответа поддержки")
    now = datetime.now(timezone.utc)
    db.add(TicketMessage(ticket_id=t.id, author="user", body=data.message, created_at=now))
    t.status, t.updated_at = "open", now
    db.commit()
    _alert(user, t, data.message, False)
    return ticket_out(t, _messages(db, t.id))


@router.post("/tickets/{ticket_id}/close")
def my_close(ticket_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = _own(db, user, ticket_id)
    t.status, t.updated_at = "closed", datetime.now(timezone.utc)
    db.commit()
    return ticket_out(t)


# ---------------- admin ----------------

@admin_router.get("")
def admin_tickets(status: str | None = Query(None, pattern="^(open|answered|closed)$"),
                  q: str | None = Query(None, max_length=64), page: int = Query(1, ge=1),
                  limit: int = Query(20, ge=1, le=100), me: User = Depends(staff_user), db: Session = Depends(get_db)):
    cond = []
    if status:
        cond.append(Ticket.status == status)
    stmt = select(Ticket, User).join(User, User.id == Ticket.user_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        cond.append(or_(*[c for c in (Ticket.topic.ilike(like), Ticket.order_ref.ilike(like), User.username.ilike(like),
                                      User.email.ilike(like), matches(Ticket.public_id, q),
                                      matches(Ticket.order_ref, q)) if c is not None]))
    total = db.scalar(select(func.count()).select_from(Ticket).join(User, User.id == Ticket.user_id).where(*cond))
    rows = db.execute(stmt.where(*cond).order_by(Ticket.updated_at.desc(), Ticket.id.desc())
                      .offset((page - 1) * limit).limit(limit)).all()
    return {"items": [ticket_out(t, user=u) for t, u in rows], "total": total, "page": page, "limit": limit,
            "open": db.scalar(select(func.count()).select_from(Ticket).where(Ticket.status == "open")) or 0}


@admin_router.get("/{ticket_id}")
def admin_ticket(ticket_id: int, me: User = Depends(staff_user), db: Session = Depends(get_db)):
    t = db.get(Ticket, ticket_id)
    if t is None:
        raise HTTPException(404, "Обращение не найдено")
    return ticket_out(t, _messages(db, t.id), db.get(User, t.user_id))


@admin_router.post("/{ticket_id}/reply")
def admin_reply(ticket_id: int, data: MessageIn, request: Request, me: User = Depends(staff_user),
                db: Session = Depends(get_db)):
    t = db.get(Ticket, ticket_id)
    if t is None:
        raise HTTPException(404, "Обращение не найдено")
    now = datetime.now(timezone.utc)
    db.add(TicketMessage(ticket_id=t.id, author="support", body=data.message, created_at=now))
    t.status, t.updated_at = "answered", now
    audit(db, request, me, "ticket_reply", target_user_id=t.user_id, target=str(t.id))
    db.commit()
    return ticket_out(t, _messages(db, t.id), db.get(User, t.user_id))


@admin_router.post("/{ticket_id}/close")
def admin_close(ticket_id: int, request: Request, me: User = Depends(staff_user), db: Session = Depends(get_db)):
    t = db.get(Ticket, ticket_id)
    if t is None:
        raise HTTPException(404, "Обращение не найдено")
    t.status, t.updated_at = "closed", datetime.now(timezone.utc)
    audit(db, request, me, "ticket_close", target_user_id=t.user_id, target=str(t.id))
    db.commit()
    return ticket_out(t)
