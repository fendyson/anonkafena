from __future__ import annotations

import random
import re
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Псевдонимы: единственное, что видит собеседник вместо реальных данных
# ---------------------------------------------------------------------------
_ADJECTIVES = [
    "Тихий", "Ночной", "Хитрый", "Смелый", "Лунный", "Быстрый", "Тёплый",
    "Холодный", "Рыжий", "Синий", "Зелёный", "Бархатный", "Стальной",
    "Солнечный", "Туманный", "Дикий", "Вежливый", "Загадочный", "Ясный",
]
_NOUNS = [
    "Лис", "Кот", "Ворон", "Ёж", "Барс", "Волк", "Сокол", "Дельфин",
    "Тигр", "Филин", "Олень", "Кит", "Сурок", "Выдра", "Пингвин", "Слон",
    "Гепард", "Бобр", "Лось", "Хорёк",
]


def make_alias(user_id: int) -> str:
    """Детерминированный псевдоним: один и тот же у пользователя, но без связи с профилем."""
    rnd = random.Random(user_id * 7919 + 13)
    tag = (user_id * 2654435761) % 10000
    return f"{rnd.choice(_ADJECTIVES)} {rnd.choice(_NOUNS)} #{tag:04d}"


# ---------------------------------------------------------------------------
# Интересы
# ---------------------------------------------------------------------------
def parse_interests(raw: str, limit: int = 8) -> list[str]:
    parts = re.split(r"[,;/|]+", raw.lower())
    result: list[str] = []
    for p in parts:
        p = re.sub(r"\s+", " ", p).strip(" .#")
        if 1 < len(p) <= 24 and p not in result:
            result.append(p)
        if len(result) >= limit:
            break
    return result


def interests_to_str(items: list[str]) -> str:
    return ",".join(items)


def interests_from_str(raw: str | None) -> list[str]:
    return [x for x in (raw or "").split(",") if x]


def shared_interests(a: str | None, b: str | None) -> list[str]:
    return sorted(set(interests_from_str(a)) & set(interests_from_str(b)))


# ---------------------------------------------------------------------------
# Возраст
# ---------------------------------------------------------------------------
def parse_age(raw: str) -> int | None:
    raw = raw.strip()
    if not raw.isdigit():
        return None
    age = int(raw)
    return age if 14 <= age <= 99 else None


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
