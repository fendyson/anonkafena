from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import aiosqlite

from utils import make_alias, utcnow

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY,
    alias         TEXT NOT NULL,
    gender        TEXT NOT NULL DEFAULT 'any',   -- m / f / any
    age           INTEGER,
    interests     TEXT NOT NULL DEFAULT '',
    pref_gender   TEXT NOT NULL DEFAULT 'any',
    pref_age_min  INTEGER NOT NULL DEFAULT 14,
    pref_age_max  INTEGER NOT NULL DEFAULT 99,
    strikes       INTEGER NOT NULL DEFAULT 0,
    banned        INTEGER NOT NULL DEFAULT 0,
    ban_reason    TEXT,
    banned_until  REAL,
    created_at    TEXT NOT NULL,
    last_seen     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS queue (
    user_id   INTEGER PRIMARY KEY,
    joined_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS chats (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_a     INTEGER NOT NULL,
    user_b     INTEGER NOT NULL,
    started_at REAL NOT NULL,
    ended_at   REAL,
    ended_by   INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS uniq_active_a ON chats(user_a) WHERE ended_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uniq_active_b ON chats(user_b) WHERE ended_at IS NULL;

CREATE TABLE IF NOT EXISTS reports (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    reporter_id INTEGER NOT NULL,
    target_id   INTEGER NOT NULL,
    chat_id     INTEGER,
    reason      TEXT NOT NULL,
    comment     TEXT,
    status      TEXT NOT NULL DEFAULT 'open',   -- open / resolved / rejected
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS violations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    chat_id    INTEGER,
    kind       TEXT NOT NULL,
    excerpt    TEXT,
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status);
CREATE INDEX IF NOT EXISTS idx_violations_user ON violations(user_id);
"""

USER_FIELDS = {
    "alias", "gender", "age", "interests", "pref_gender",
    "pref_age_min", "pref_age_max", "strikes", "banned",
    "ban_reason", "banned_until", "last_seen",
}


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._db: aiosqlite.Connection | None = None

    # ------------------------------------------------------------------ infra
    async def connect(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.path)
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    @property
    def db(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("Database is not connected")
        return self._db

    # ------------------------------------------------------------------ users
    async def ensure_user(self, user_id: int) -> dict[str, Any]:
        user = await self.get_user(user_id)
        if user is None:
            now = utcnow()
            await self.db.execute(
                "INSERT OR IGNORE INTO users(user_id, alias, created_at, last_seen) VALUES (?,?,?,?)",
                (user_id, make_alias(user_id), now, now),
            )
            await self.db.commit()
            user = await self.get_user(user_id)
        else:
            await self.db.execute("UPDATE users SET last_seen=? WHERE user_id=?", (utcnow(), user_id))
            await self.db.commit()
        assert user is not None
        return user

    async def get_user(self, user_id: int) -> dict[str, Any] | None:
        async with self.db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def update_user(self, user_id: int, **fields: Any) -> None:
        clean = {k: v for k, v in fields.items() if k in USER_FIELDS}
        if not clean:
            return
        sets = ", ".join(f"{k}=?" for k in clean)
        await self.db.execute(f"UPDATE users SET {sets} WHERE user_id=?", (*clean.values(), user_id))
        await self.db.commit()

    async def add_strike(self, user_id: int) -> int:
        await self.db.execute("UPDATE users SET strikes=strikes+1 WHERE user_id=?", (user_id,))
        await self.db.commit()
        user = await self.get_user(user_id)
        return int(user["strikes"]) if user else 0

    async def set_ban(self, user_id: int, banned: bool, reason: str | None = None, until: float | None = None) -> None:
        await self.db.execute(
            "UPDATE users SET banned=?, ban_reason=?, banned_until=? WHERE user_id=?",
            (1 if banned else 0, reason, until, user_id),
        )
        await self.db.commit()

    async def is_banned(self, user_id: int) -> tuple[bool, str | None]:
        user = await self.get_user(user_id)
        if not user:
            return False, None
        if not user["banned"]:
            return False, None
        until = user["banned_until"]
        if until and until < time.time():
            await self.set_ban(user_id, False)
            return False, None
        return True, user["ban_reason"] or "нарушение правил"

    async def ban_list(self, limit: int = 20) -> list[dict[str, Any]]:
        async with self.db.execute(
            "SELECT * FROM users WHERE banned=1 ORDER BY last_seen DESC LIMIT ?", (limit,)
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]

    # ------------------------------------------------------------------ queue
    async def in_queue(self, user_id: int) -> bool:
        async with self.db.execute("SELECT 1 FROM queue WHERE user_id=?", (user_id,)) as cur:
            return await cur.fetchone() is not None

    async def join_queue(self, user_id: int) -> None:
        await self.db.execute(
            "INSERT OR REPLACE INTO queue(user_id, joined_at) VALUES (?,?)", (user_id, time.time())
        )
        await self.db.commit()

    async def leave_queue(self, user_id: int) -> None:
        await self.db.execute("DELETE FROM queue WHERE user_id=?", (user_id,))
        await self.db.commit()

    async def queue_candidates(self, exclude_id: int) -> list[dict[str, Any]]:
        async with self.db.execute(
            """SELECT u.*, q.joined_at AS queued_at
               FROM queue q JOIN users u ON u.user_id = q.user_id
               WHERE q.user_id != ? AND u.banned = 0
                 AND NOT EXISTS (
                     SELECT 1 FROM chats c
                     WHERE c.ended_at IS NULL AND (c.user_a = q.user_id OR c.user_b = q.user_id)
                 )
               ORDER BY q.joined_at ASC""",
            (exclude_id,),
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def queue_size(self) -> int:
        async with self.db.execute("SELECT COUNT(*) AS n FROM queue") as cur:
            row = await cur.fetchone()
        return int(row["n"]) if row else 0

    async def drop_stale_queue(self, ttl_seconds: float) -> int:
        cur = await self.db.execute(
            "DELETE FROM queue WHERE joined_at < ?", (time.time() - ttl_seconds,)
        )
        await self.db.commit()
        return cur.rowcount or 0

    # ------------------------------------------------------------------ chats
    async def active_chat(self, user_id: int) -> dict[str, Any] | None:
        async with self.db.execute(
            "SELECT * FROM chats WHERE ended_at IS NULL AND (user_a=? OR user_b=?) LIMIT 1",
            (user_id, user_id),
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def create_chat(self, user_a: int, user_b: int) -> int:
        async with self.db.execute(
            "INSERT INTO chats(user_a, user_b, started_at) VALUES (?,?,?)",
            (user_a, user_b, time.time()),
        ) as cur:
            chat_id = int(cur.lastrowid)
        await self.db.commit()
        return chat_id

    async def end_chat(self, chat_id: int, ended_by: int) -> None:
        await self.db.execute(
            "UPDATE chats SET ended_at=?, ended_by=? WHERE id=? AND ended_at IS NULL",
            (time.time(), ended_by, chat_id),
        )
        await self.db.commit()

    async def end_chat_for_user(self, user_id: int, ended_by: int) -> dict[str, Any] | None:
        chat = await self.active_chat(user_id)
        if chat:
            await self.end_chat(int(chat["id"]), ended_by)
        return chat

    async def partner_of(self, chat: dict[str, Any], user_id: int) -> int:
        return int(chat["user_b"]) if int(chat["user_a"]) == user_id else int(chat["user_a"])

    # ------------------------------------------------------------------ moderation
    async def add_report(
        self, reporter_id: int, target_id: int, reason: str,
        chat_id: int | None = None, comment: str | None = None,
    ) -> int:
        async with self.db.execute(
            "INSERT INTO reports(reporter_id, target_id, chat_id, reason, comment, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (reporter_id, target_id, chat_id, reason, comment, time.time()),
        ) as cur:
            report_id = int(cur.lastrowid)
        await self.db.commit()
        return report_id

    async def open_reports(self, limit: int = 20) -> list[dict[str, Any]]:
        async with self.db.execute(
            "SELECT * FROM reports WHERE status='open' ORDER BY created_at ASC LIMIT ?", (limit,)
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def resolve_report(self, report_id: int, status: str = "resolved") -> None:
        await self.db.execute("UPDATE reports SET status=? WHERE id=?", (status, report_id))
        await self.db.commit()

    async def reports_against(self, user_id: int) -> int:
        async with self.db.execute(
            "SELECT COUNT(*) AS n FROM reports WHERE target_id=? AND status!='rejected'", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        return int(row["n"]) if row else 0

    async def add_violation(
        self, user_id: int, kind: str, excerpt: str = "", chat_id: int | None = None
    ) -> None:
        await self.db.execute(
            "INSERT INTO violations(user_id, chat_id, kind, excerpt, created_at) VALUES (?,?,?,?,?)",
            (user_id, chat_id, kind, excerpt[:200], time.time()),
        )
        await self.db.commit()

    # ------------------------------------------------------------------ stats
    async def stats(self) -> dict[str, int]:
        out: dict[str, int] = {}
        queries = {
            "users": "SELECT COUNT(*) n FROM users",
            "banned": "SELECT COUNT(*) n FROM users WHERE banned=1",
            "queue": "SELECT COUNT(*) n FROM queue",
            "active_chats": "SELECT COUNT(*) n FROM chats WHERE ended_at IS NULL",
            "chats_total": "SELECT COUNT(*) n FROM chats",
            "reports_open": "SELECT COUNT(*) n FROM reports WHERE status='open'",
            "violations": "SELECT COUNT(*) n FROM violations",
        }
        for key, sql in queries.items():
            async with self.db.execute(sql) as cur:
                row = await cur.fetchone()
            out[key] = int(row["n"]) if row else 0
        return out
