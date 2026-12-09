from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Автофильтры. Три уровня:
#   block — сообщение не доходит до собеседника (ссылки, мат)
#   mask  — персональные данные заменяются на «скрыто» и сообщение уходит
#   ok    — всё чисто
# ---------------------------------------------------------------------------

_URL_RE = re.compile(
    r"(https?://\S+|www\.\S+"
    r"|(?<![\w@])(?:[a-z0-9-]+\.)+(?:ru|com|net|org|io|me|tv|xyz|info|site|online|store|app|dev|tg|su|рф)(?:/\S*)?)",
    re.IGNORECASE,
)
_TG_RE = re.compile(r"(?:^|[\s(])@[A-Za-z0-9_]{4,32}\b")
_INVITE_RE = re.compile(r"(?:t\.me|telegram\.me|joinchat)/\+?[A-Za-z0-9_-]+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<![\w])\+?\d[\d\s\-()]{8,}\d(?![\w])")

# Корни мата (русский + самые частые англицизмы). Проверяем по нормализованному тексту.
_PROFANITY = [
    # русские корни (проверяются как начало слова + частые приставки)
    "хуй", "хуя", "хую", "хуё", "хуе", "хуи", "похуй", "нахуй", "нихуя",
    "охуе", "ахуе", "пизд", "распизд", "бляд", "блят", "блядь",
    "ебат", "ебал", "ебан", "ебуч", "еблан", "ёбан", "ёбн",
    "заеб", "наеб", "уеб", "въеб", "выеб", "отъеб", "разъеб", "долбоеб",
    "залуп", "мудак", "мудил", "гандон", "гондон", "дроч", "шлюх",
    "пидор", "пидар", "срак", "жоп", "сука", "суки", "мраз",
    # английские
    "fuck", "shit", "bitch", "cunt", "asshole",
]
# Слова-исключения, где корень встречается без мата (расширяйте при необходимости)
_WHITELIST: set[str] = set()

_LEET = str.maketrans({"@": "а", "0": "о", "3": "е", "4": "а", "1": "и", "$": "с", "!": "и"})


@dataclass
class CheckResult:
    allowed: bool
    text: str
    violations: list[str] = field(default_factory=list)  # link / profanity / phone / email / username
    masked: list[str] = field(default_factory=list)       # что именно скрыли

    @property
    def blocked(self) -> bool:
        return not self.allowed


def _normalize(text: str) -> str:
    return text.lower().translate(_LEET)


def _contains_profanity(text: str) -> str | None:
    norm = _normalize(text)
    norm = re.sub(r"[^\wа-яё]+", " ", norm)
    for word in norm.split():
        if word in _WHITELIST:
            continue
        for root in _PROFANITY:
            if word.startswith(root):
                return root
    return None


def mask_personal_data(text: str) -> tuple[str, list[str]]:
    """Заменяет персональные данные на «скрыто», не раскрывая их собеседнику."""
    found: list[str] = []
    if _EMAIL_RE.search(text):
        text = _EMAIL_RE.sub("«e-mail скрыт»", text)
        found.append("email")
    if _PHONE_RE.search(text):
        text = _PHONE_RE.sub("«номер скрыт»", text)
        found.append("phone")
    if _TG_RE.search(text):
        text = _TG_RE.sub(" «@username скрыт»", text)
        found.append("username")
    return text, found


def check_message(text: str | None) -> CheckResult:
    """Проверяет текст/подпись к медиа перед пересылкой собеседнику."""
    if not text:
        return CheckResult(allowed=True, text="")

    if _INVITE_RE.search(text) or _URL_RE.search(text):
        return CheckResult(allowed=False, text=text, violations=["link"])

    profanity = _contains_profanity(text)
    if profanity:
        return CheckResult(allowed=False, text=text, violations=["profanity"])

    masked_text, masked = mask_personal_data(text)
    return CheckResult(allowed=True, text=masked_text, masked=masked)


def violation_notice(violations: list[str], strikes: int, max_strikes: int) -> str:
    if "link" in violations:
        head = "🔗 <b>Ссылки запрещены.</b> Сообщение не отправлено."
    elif "profanity" in violations:
        head = "🤬 <b>Нецензурная лексика запрещена.</b> Сообщение не отправлено."
    else:
        head = "⚠️ <b>Сообщение не отправлено.</b>"
    return (
        f"{head}\n"
        f"Нарушение {strikes}/{max_strikes}. "
        f"После {max_strikes} нарушений аккаунт блокируется автоматически."
    )
