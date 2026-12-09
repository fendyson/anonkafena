from __future__ import annotations

import html
import logging
import time

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

import keyboards as kb
import service
import texts
from config import settings
from db import Database

log = logging.getLogger(__name__)
router = Router(name="admin")


def _is_admin(user_id: int | None) -> bool:
    return user_id is not None and user_id in settings.admin_ids


@router.message(Command("admin"))
async def cmd_admin(message: Message, db: Database) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        await message.answer(texts.ADMIN_NO_ACCESS)
        return
    s = await db.stats()
    await message.answer(
        "<b>🛠 Админ-панель</b>\n\n"
        f"Пользователей: <b>{s['users']}</b>\n"
        f"В очереди: <b>{s['queue']}</b>\n"
        f"Активных чатов: <b>{s['active_chats']}</b>\n"
        f"Всего чатов: <b>{s['chats_total']}</b>\n"
        f"Забанено: <b>{s['banned']}</b>\n"
        f"Открытых жалоб: <b>{s['reports_open']}</b>\n"
        f"Нарушений: <b>{s['violations']}</b>\n\n"
        "Команды: /reports, /stats, /ban &lt;id|reply&gt; [причина], /unban &lt;id&gt;"
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message, db: Database) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    s = await db.stats()
    await message.answer(
        f"👥 {s['users']} · 🔍 {s['queue']} · 💬 {s['active_chats']} · "
        f"🚩 {s['reports_open']} · ⛔️ {s['banned']}"
    )


@router.message(Command("reports"))
async def cmd_reports(message: Message, db: Database) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    reports = await db.open_reports()
    if not reports:
        await message.answer("✅ Открытых жалоб нет.")
        return
    for r in reports:
        reporter = await db.get_user(int(r["reporter_id"]))
        target = await db.get_user(int(r["target_id"]))
        text = (
            f"🚩 <b>Жалоба #{r['id']}</b>\n"
            f"На: {html.escape((target or {}).get('alias', str(r['target_id'])))} "
            f"(<code>{r['target_id']}</code>)\n"
            f"От: {html.escape((reporter or {}).get('alias', str(r['reporter_id'])))}\n"
            f"Причина: <b>{kb.REPORT_REASONS.get(r['reason'], r['reason'])}</b>\n"
            f"Комментарий: {html.escape(r['comment'] or '—')}"
        )
        await message.answer(text, reply_markup=kb.admin_report_kb(int(r["id"]), int(r["target_id"])))


@router.message(Command("ban"))
async def cmd_ban(message: Message, db: Database, bot: Bot) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    args = (message.text or "").split(maxsplit=2)
    target_id: int | None = None
    reason = "решение администратора"

    if message.reply_to_message and message.reply_to_message.from_user:
        target_id = message.reply_to_message.from_user.id
        reason = " ".join(args[1:]).strip() or reason
    elif len(args) >= 2 and args[1].isdigit():
        target_id = int(args[1])
        if len(args) == 3:
            reason = args[2]
    if target_id is None:
        await message.answer("Использование: /ban &lt;id&gt; [причина] или ответом на сообщение.")
        return

    await service.ban_user(bot, db, target_id, reason)
    await message.answer(f"⛔️ Пользователь <code>{target_id}</code> забанен. Причина: {html.escape(reason)}")


@router.message(Command("unban"))
async def cmd_unban(message: Message, db: Database) -> None:
    if not _is_admin(message.from_user.id if message.from_user else None):
        return
    args = (message.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].strip().isdigit():
        await message.answer("Использование: /unban &lt;id&gt;")
        return
    target_id = int(args[1].strip())
    await db.set_ban(target_id, False, None)
    await db.update_user(target_id, strikes=0)
    await message.answer(f"✅ Пользователь <code>{target_id}</code> разбанен, страйки сброшены.")


# ------------------------------------------------------------------ callbacks
@router.callback_query(F.data.startswith("mod:"))
async def cb_mod_action(call: CallbackQuery, db: Database, bot: Bot) -> None:
    if not _is_admin(call.from_user.id if call.from_user else None):
        await call.answer("Недостаточно прав", show_alert=True)
        return
    if not call.data:
        return
    parts = call.data.split(":")
    if len(parts) != 4:
        await call.answer("Некорректная кнопка", show_alert=True)
        return
    _, action, report_raw, target_raw = parts
    if not (report_raw.isdigit() and target_raw.isdigit()):
        await call.answer("Некорректные данные", show_alert=True)
        return
    report_id, target_id = int(report_raw), int(target_raw)
    target = await db.get_user(target_id)
    alias = html.escape((target or {}).get("alias", str(target_id)))

    if action == "reject":
        await db.resolve_report(report_id, "rejected")
        result = f"✅ Жалоба #{report_id} отклонена."
    elif action in ("ban", "ban7"):
        if action == "ban":
            await service.ban_user(bot, db, target_id, "подтверждённая жалоба")
            result = f"⛔️ {alias} забанен навсегда."
        else:
            until = time.time() + 7 * 86400
            await service.ban_user(bot, db, target_id, "жалоба: бан на 7 дней", until=until)
            result = f"⛔️ {alias} забанен на 7 дней."
        await db.resolve_report(report_id, "resolved")
    else:
        await call.answer("Неизвестное действие", show_alert=True)
        return

    if call.message:
        try:
            await call.message.edit_text(
                (call.message.html_text or "") + f"\n\n<b>{result}</b>",
                reply_markup=None,
            )
        except Exception:  # сообщение могло устареть
            await call.message.answer(result)
    await call.answer(result)
