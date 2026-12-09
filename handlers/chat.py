from __future__ import annotations

import html
import logging
import time
from collections import defaultdict, deque
from typing import Any

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramNetworkError
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

import keyboards as kb
import service
import texts
from config import settings
from db import Database
from moderation import check_message, violation_notice

log = logging.getLogger(__name__)
router = Router(name="chat")

# Последние сообщения по чату — только для админов при жалобе (в памяти, не в БД)
# хранятся в service.RECENT
# Антифлуд
_TIMES: dict[int, deque[float]] = defaultdict(lambda: deque(maxlen=100))
_MASK_NOTICE_AT: dict[int, float] = {}


def _flooding(user_id: int) -> bool:
    now = time.monotonic()
    q = _TIMES[user_id]
    while q and now - q[0] > settings.rate_limit_window:
        q.popleft()
    q.append(now)
    return len(q) > settings.rate_limit_messages


async def _deliver(action, attempts: int = 3, delay: float = 1.5):
    """Повторяет отправку при сетевых сбоях (нестабильный прокси/VPN)."""
    for i in range(1, attempts + 1):
        try:
            return await action()
        except TelegramNetworkError:
            if i == attempts:
                raise
            await asyncio.sleep(delay)


async def _state_guard(message: Message, state: FSMContext) -> bool:
    """Во время заполнения настроек/жалобы сообщения не пересылаем собеседнику."""
    if await state.get_state() is not None:
        await message.answer("✍️ Сначала завершите действие или отправьте /cancel.")
        return True
    return False


async def _violation(
    bot: Bot, db: Database, message: Message, chat: dict[str, Any],
    violations: list[str],
) -> None:
    assert message.from_user is not None
    uid = message.from_user.id
    excerpt = message.text or message.caption or ""
    await db.add_violation(uid, ",".join(violations), excerpt, int(chat["id"]))
    strikes = await db.add_strike(uid)
    if strikes >= settings.max_strikes:
        await service.ban_user(
            bot, db, uid, f"автоблокировка: {', '.join(violations)} (страйки {strikes})"
        )
        for admin_id in settings.admin_ids:
            try:
                await bot.send_message(
                    admin_id,
                    "⛔️ <b>Автоблокировка</b>\n"
                    f"Пользователь: <code>{uid}</code>\n"
                    f"Нарушения: {html.escape(', '.join(violations))}\n"
                    f"Текст: {html.escape(excerpt[:200])}",
                )
            except TelegramAPIError:
                pass
        return
    await message.answer(violation_notice(violations, strikes, settings.max_strikes))


async def _mask_notice(message: Message, items: list[str]) -> None:
    assert message.from_user is not None
    now = time.monotonic()
    if now - _MASK_NOTICE_AT.get(message.from_user.id, 0) < 60:
        return
    _MASK_NOTICE_AT[message.from_user.id] = now
    names = {"email": "e-mail", "phone": "номер телефона", "username": "@username"}
    await message.answer(texts.MASK_NOTICE.format(items=", ".join(names.get(i, i) for i in items)))


# ------------------------------------------------------------------ text relay
@router.message(F.text, ~F.text.startswith("/"))
async def relay_text(message: Message, db: Database, bot: Bot, state: FSMContext) -> None:
    if message.chat.type != "private":
        return
    if message.from_user is None or not message.text:
        return
    if await _state_guard(message, state):
        return
    banned, reason = await db.is_banned(message.from_user.id)
    if banned:
        await message.answer(texts.BANNED.format(reason=html.escape(reason or "нарушение правил")))
        return
    chat = await db.active_chat(message.from_user.id)
    if not chat:
        await message.answer(texts.NOT_IN_CHAT, reply_markup=kb.main_menu())
        return
    if _flooding(message.from_user.id):
        await message.answer("⏳ Слишком часто. Подождите пару секунд.")
        return

    result = check_message(message.text)
    if not result.allowed:
        await _violation(bot, db, message, chat, result.violations)
        return

    partner_id = await db.partner_of(chat, message.from_user.id)
    service.remember(int(chat["id"]), message.from_user.id, result.text)
    try:
        await _deliver(lambda: bot.send_message(partner_id, html.escape(result.text)))
    except TelegramForbiddenError as exc:
        log.warning("relay forbidden %s -> %s: %s", message.from_user.id, partner_id, exc)
        await db.end_chat(int(chat["id"]), ended_by=0)
        service.drop_chat(int(chat["id"]))
        await message.answer(
            "⚠️ Собеседник стал недоступен. Чат завершён.\nНажмите 🔍 Поиск, чтобы найти нового.",
            reply_markup=kb.main_menu(),
        )
        return
    except TelegramAPIError as exc:
        log.warning("relay failed %s -> %s: %s", message.from_user.id, partner_id, exc)
        await message.answer("⚠️ Telegram нестабилен, сообщение не доставлено. Попробуйте ещё раз.")
        return
    if result.masked:
        await _mask_notice(message, result.masked)


# ----------------------------------------------------------------- media relay
MEDIA = (
    F.photo | F.video | F.voice | F.audio | F.document | F.sticker
    | F.animation | F.video_note
)


@router.message(MEDIA)
async def relay_media(message: Message, db: Database, bot: Bot, state: FSMContext) -> None:
    if message.chat.type != "private":
        return
    if message.from_user is None:
        return
    if await _state_guard(message, state):
        return
    banned, reason = await db.is_banned(message.from_user.id)
    if banned:
        await message.answer(texts.BANNED.format(reason=html.escape(reason or "нарушение правил")))
        return
    chat = await db.active_chat(message.from_user.id)
    if not chat:
        await message.answer(texts.NOT_IN_CHAT, reply_markup=kb.main_menu())
        return
    if _flooding(message.from_user.id):
        await message.answer("⏳ Слишком часто. Подождите пару секунд.")
        return

    result = check_message(message.caption)
    if not result.allowed:
        await _violation(bot, db, message, chat, result.violations)
        return

    partner_id = await db.partner_of(chat, message.from_user.id)
    service.remember(int(chat["id"]), message.from_user.id, message.caption or f"[{message.content_type}]")
    try:
        if result.text:
            await _deliver(lambda: bot.copy_message(
                chat_id=partner_id,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
                caption=html.escape(result.text),
            ))
        else:
            await _deliver(lambda: bot.copy_message(
                chat_id=partner_id,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            ))
    except TelegramForbiddenError as exc:
        log.warning("media relay forbidden: %s", exc)
        await db.end_chat(int(chat["id"]), ended_by=0)
        service.drop_chat(int(chat["id"]))
        await message.answer(
            "⚠️ Собеседник стал недоступен. Чат завершён.\nНажмите 🔍 Поиск, чтобы найти нового.",
            reply_markup=kb.main_menu(),
        )
        return
    except TelegramAPIError as exc:
        log.warning("media relay failed: %s", exc)
        await message.answer("⚠️ Telegram нестабилен, медиа не доставлено. Попробуйте ещё раз.")
        return
    if result.masked:
        await _mask_notice(message, result.masked)


@router.message(F.contact | F.location | F.venue)
async def relay_contact(message: Message, db: Database, state: FSMContext) -> None:
    if message.chat.type != "private":
        return
    if message.from_user is None:
        return
    if await _state_guard(message, state):
        return
    chat = await db.active_chat(message.from_user.id)
    if not chat:
        await message.answer(texts.NOT_IN_CHAT)
        return
    await message.answer("🛡 Контакты и геолокация не передаются собеседнику — это личные данные.")


# --------------------------------------------------------------- admin alerts
async def send_report_to_admins(
    bot: Bot, db: Database, *, reporter_id: int, target_id: int, chat_id: int,
    reason: str, comment: str | None, report_id: int | None = None,
) -> None:
    if not settings.admin_ids:
        return
    reporter = await db.get_user(reporter_id)
    target = await db.get_user(target_id)
    reports_count = await db.reports_against(target_id)

    lines = [
        "🚩 <b>Новая жалоба</b>",
        "",
        f"На: <b>{html.escape((target or {}).get('alias', str(target_id)))}</b> "
        f"(<code>{target_id}</code>)",
        f"От: {html.escape((reporter or {}).get('alias', str(reporter_id)))} "
        f"(<code>{reporter_id}</code>)",
        f"Причина: <b>{kb.REPORT_REASONS.get(reason, reason)}</b>",
        f"Жалоб на пользователя: {reports_count}",
    ]
    if comment:
        lines.append(f"Комментарий: {html.escape(comment)}")
    recent = service.recent_for(chat_id)[-5:]
    if recent:
        lines.append("\n<b>Последние сообщения:</b>")
        for uid, text in recent:
            who = "нарушитель" if uid == target_id else "заявитель"
            lines.append(f"• [{who}] {html.escape(text[:160])}")

    markup = kb.admin_report_kb(report_id, target_id) if report_id else None
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(admin_id, "\n".join(lines), reply_markup=markup)
        except TelegramAPIError as exc:
            log.warning("admin notify failed %s: %s", admin_id, exc)


# -------------------------------------------------------------------- fallback
@router.message(F.text.startswith("/"))
async def unknown_command(message: Message) -> None:
    await message.answer("❓ Неизвестная команда. Список команд: /help")
