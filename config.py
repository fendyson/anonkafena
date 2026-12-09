from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    token: str = os.getenv("BOT_TOKEN", "").strip()
    admin_ids: tuple[int, ...] = tuple(
        int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.strip().isdigit()
    )
    db_path: str = os.getenv("DB_PATH", "data/anonchat.db")
    max_strikes: int = _int("MAX_STRIKES", 3)
    rate_limit_messages: int = _int("RATE_LIMIT_MESSAGES", 6)
    rate_limit_window: float = _float("RATE_LIMIT_WINDOW", 4.0)
    # Максимальное количество интересов у пользователя
    max_interests: int = _int("MAX_INTERESTS", 8)
    # Через сколько минут ожидания пользователь выпадает из очереди
    queue_ttl_minutes: int = _int("QUEUE_TTL_MINUTES", 30)
    # Прокси для доступа к Telegram API, например socks5://127.0.0.1:1080
    proxy_url: str = os.getenv("PROXY_URL", "").strip()
    # Альтернативный адрес Bot API (свой reverse-proxy / Vercel)
    bot_api_base: str = os.getenv("BOT_API_BASE", "").strip().rstrip("/")
    # Таймаут long polling; при работе через релей должен быть небольшим
    polling_timeout: int = _int("POLLING_TIMEOUT", 0)

    @property
    def db_file(self) -> Path:
        p = Path(self.db_path)
        return p if p.is_absolute() else BASE_DIR / p


settings = Settings()
