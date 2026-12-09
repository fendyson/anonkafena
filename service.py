from __future__ import annotations

import html
import logging
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

import aiosqlite
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

import texts
from config import settings
from db import Database
from matching import GENDERS, find_partner
from utils import interests_from_str

log = logging.getLogger(__name__)

# Последние сообщения по чату — только для админов при жалобе (в памяти, не в БД)
RECENT: dict[int, deque[tuple[int, str]]] = defaultdict(lambda: deque(maxlen=8))


def remember(chat_id: int, user_id: int, text: str) -> None:
    RECENT[chat_id].append((user_id, text[:300]))


def recent_for(chat_id: int) -> list[tuple[int, str]]:
    return list(RECENT.get(chat_id, []))


def drop_chat(chat_id: int) -> None:
    RECENT.pop(chat_id, None)


@dataclass
class SearchResult:
    status: str  # matched / queued / already_chat / already_queue
    partner: dict[str, Any] | None = None
    chat_id: int | None = None
    strict: bool = True


def partner_details(partner: dict[str, Any], me: dict[str, Any]) -> str:
    lines: list[str] = []
    if partner.get("gender") in ("m", "f"):
        lines.append(f"Пол: {GENDERS[partner['gender']]}")
    if partner.get("age"):
        lines.append(f"Возраст: {partner['age']}")
    shared = sorted(
        set(interests_from_str(me.get("interests")))
        & set(interests_from_str(partner.get("interests")))
    )
    if shared:
        lines.append("Общие интересы: " + html.escape(", ".join(shared[:6])))
    elif partner.get("interests"):
        lines.append("Интересы: " + html.escape(", ".join(interests_from_str(partner["interests"])[:6])))
    else:
        lines.append("Интересы не указаны")
    return "\n".join(lines)


async def do_search(db: Database, user_id: int) -> SearchResult:
    await db.drop_stale_queue(settings.queue_ttl_minutes * 60)
    if await db.active_chat(user_id):
        return SearchResult("already_chat")
    if await db.in_queue(user_id):
        return SearchResult("already_queue")

    me = await db.ensure_user(user_id)
    match = await find_partner(db, me)
    if match is None:
        await db.join_queue(user_id)
        return SearchResult("queued")

    partner, strict = match
    await db.leave_queue(user_id)
    await db.leave_queue(int(partner["user_id"]))
    try:
        chat_id = await db.create_chat(user_id, int(partner["user_id"]))
    except aiosqlite.IntegrityError:
        # Гонка: собеседник успел начать другой чат
        log.info("race on chat create for %s", user_id)
        await db.join_queue(user_id)
        return SearchResult("queued")
    return SearchResult("matched", partner=partner, chat_id=chat_id, strict=strict)


async def notify_match(
    bot: Bot, db: Database, chat_id: int, user_a: int, user_b: int, strict: bool
) -> None:
    a = await db.ensure_user(user_a)
    b = await db.ensure_user(user_b)
    for me, other in ((a, b), (b, a)):
        template = texts.MATCHED if strict else texts.MATCHED_RELAXED
        text = template.format(
            alias=html.escape(other["alias"]), details=partner_details(other, me)
        )
        try:
            await bot.send_message(int(me["user_id"]), text)
        except TelegramAPIError as exc:
            log.warning("match notify failed for %s: %s", me["user_id"], exc)


async def close_chat_and_notify(
    bot: Bot, db: Database, user_id: int, by_user: bool = True
) -> dict[str, Any] | None:
    chat = await db.end_chat_for_user(user_id, ended_by=user_id)
    if not chat:
        return None
    drop_chat(int(chat["id"]))
    partner_id = int(chat["user_b"]) if int(chat["user_a"]) == user_id else int(chat["user_a"])
    try:
        await bot.send_message(partner_id, texts.PARTNER_LEFT)
    except TelegramAPIError:
        pass
    if by_user:
        try:
            await bot.send_message(user_id, texts.YOU_LEFT)
        except TelegramAPIError:
            pass
    return chat


async def ban_user(
    bot: Bot, db: Database, user_id: int, reason: str, until: float | None = None
) -> None:
    await db.set_ban(user_id, True, reason, until)
    await db.leave_queue(user_id)
    chat = await db.active_chat(user_id)
    if chat:
        await db.end_chat(int(chat["id"]), ended_by=0)
        drop_chat(int(chat["id"]))
        partner_id = int(chat["user_b"]) if int(chat["user_a"]) == user_id else int(chat["user_a"])
        try:
            await bot.send_message(
                partner_id,
                "⛔️ Чат завершён: собеседник заблокирован модерацией.\n\n"
                "Нажмите 🔍 Поиск, чтобы найти нового.",
            )
        except TelegramAPIError:
            pass
    try:
        await bot.send_message(user_id, texts.BANNED.format(reason=html.escape(reason)))
    except TelegramAPIError:
        pass
