from __future__ import annotations

import random
from typing import Any

from db import Database
from utils import interests_from_str

GENDERS = {"m": "парень", "f": "девушка", "any": "не указан"}


def gender_ok(pref: str | None, gender: str | None) -> bool:
    if (pref or "any") == "any":
        return True
    if not gender or gender == "any":
        return False
    return pref == gender


def age_ok(age: int | None, lo: int, hi: int) -> bool:
    return age is None or lo <= age <= hi


def _shared(a: dict[str, Any], b: dict[str, Any]) -> set[str]:
    return set(interests_from_str(a.get("interests"))) & set(interests_from_str(b.get("interests")))


def _eligible(me: dict[str, Any], other: dict[str, Any], strict: bool) -> bool:
    if int(other["user_id"]) == int(me["user_id"]):
        return False
    if not gender_ok(me.get("pref_gender"), other.get("gender")):
        return False
    if not gender_ok(other.get("pref_gender"), me.get("gender")):
        return False
    if strict:
        if not age_ok(other.get("age"), int(me.get("pref_age_min") or 14), int(me.get("pref_age_max") or 99)):
            return False
        if not age_ok(me.get("age"), int(other.get("pref_age_min") or 14), int(other.get("pref_age_max") or 99)):
            return False
    return True


def _weight(me: dict[str, Any], other: dict[str, Any]) -> float:
    shared = _shared(me, other)
    weight = 1.0 + 3.0 * len(shared)
    if me.get("age") is not None and other.get("age") is not None:
        weight += 1.0
    if me.get("gender") not in (None, "any") and other.get("gender") not in (None, "any"):
        weight += 1.0
    return weight


async def find_partner(
    db: Database, me: dict[str, Any]
) -> tuple[dict[str, Any], bool] | None:
    """Возвращает (анкета собеседника, точное_совпадение) или None."""
    candidates = await db.queue_candidates(int(me["user_id"]))
    if not candidates:
        return None

    for strict in (True, False):
        pool = [c for c in candidates if _eligible(me, c, strict)]
        if not pool:
            continue
        weights = [_weight(me, c) for c in pool]
        chosen = random.choices(pool, weights=weights, k=1)[0]
        return chosen, strict
    return None
