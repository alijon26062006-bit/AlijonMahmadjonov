"""Пять ролей и что каждой можно. Проверяется на каждом запросе."""

from __future__ import annotations

RANK = {"VIEWER": 0, "EMPLOYEE": 1, "SUPERVISOR": 2, "ADMIN": 3, "OWNER": 4}
ROLE_NAMES = {"OWNER": "Владелец", "ADMIN": "Управляющий", "SUPERVISOR": "Руководитель", "EMPLOYEE": "Сотрудник", "VIEWER": "Просмотр"}

BASE = {
    "VIEWER": {"see_all"},
    "EMPLOYEE": {"scan"},
    "SUPERVISOR": {"scan", "see_all", "correct_others"},
    "ADMIN": {"scan", "see_all", "correct_others", "staff", "export", "journal"},
    "OWNER": {"scan", "see_all", "correct_others", "staff", "export", "journal", "invite", "revision", "settings"},
}


def permissions(role: str, store) -> set[str]:
    p = set(BASE[role])
    if role == "ADMIN":
        if store["admins_can_invite"]:
            p.add("invite")
        if store["admins_manage_revision"]:
            p.add("revision")
    if store["staff_see_total"] or "see_all" in p:
        p.add("see_total")
    return p


def can_manage(actor: str, target: str) -> bool:
    """Менять можно только тех, кто ниже. Владелец может менять и других владельцев."""
    return actor == "OWNER" or RANK[actor] > RANK[target]


def can_grant(actor: str, role: str) -> bool:
    return actor == "OWNER" or RANK[actor] > RANK[role]
