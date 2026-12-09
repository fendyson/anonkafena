from __future__ import annotations

import html
import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

import keyboards as kb
import service
import texts
from config import settings
from db import Database
from matching import GENDERS
from utils import interests_from_str, parse_age, parse_interests

log = logging.getLogger(__name__)
router = Router(name="user")


class SettingsSG(StatesGroup):
    age = State()
    pref_age = State()
    interests = State()


class ReportSG(StatesGroup):
    comment = State()


# --------------------------------------------------------------------- utils
async def _guard(message: Message, db: Database) -> bool:
    """True — можно продолжать; False — пользователь забанен."""
    assert message.from_user is not None
    banned, reason = await db.is_banned(message.from_user.id)
    if banned:
        await message.answer(texts.BANNED.format(reason=html.escape(reason or "нарушение правил")))
        return False
    return True


def _profile_text(user: dict) -> str:
    age = user.get("age")
    interests = interests_from_str(user.get("interests"))
    return texts.PROFILE.format(
        alias=user["alias"],
        gender=GENDERS.get(user.get("gender") or "any", "не указан"),
        age=age if age else "не указан",
        interests=", ".join(html.escape(i) for i in interests) if interests else "не указаны",
        pref_gender=GENDERS.get(user.get("pref_gender") or "any", "любой"),
        pref_age_min=user.get("pref_age_min", 14),
        pref_age_max=user.get("pref_age_max", 99),
    )


def _settings_text(user: dict) -> str:
    age = user.get("age")
    interests = interests_from_str(user.get("interests"))
    return texts.SETTINGS_MENU.format(
        gender=GENDERS.get(user.get("gender") or "any", "не указан"),
        age=age if age else "не указан",
        interests=", ".join(html.escape(i) for i in interests) if interests else "не указаны",
        pref_gender=GENDERS.get(user.get("pref_gender") or "any", "любой"),
        pref_age_min=user.get("pref_age_min", 14),
        pref_age_max=user.get("pref_age_max", 99),
    )


async def run_search(message: Message, db: Database, bot: Bot) -> None:
    assert message.from_user is not None
    result = await service.do_search(db, message.from_user.id)
    if result.status == "already_chat":
        await message.answer(texts.ALREADY_CHATTING)
    elif result.status == "already_queue":
        await message.answer(texts.ALREADY_SEARCHING)
    elif result.status == "matched" and result.partner and result.chat_id:
        await service.notify_match(
            bot, db, result.chat_id, message.from_user.id,
            int(result.partner["user_id"]), result.strict,
        )
    else:
        await message.answer(texts.NO_PARTNER)


# ---------------------------------------------------------------- basic menu
@router.message(CommandStart())
async def cmd_start(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    if not await _guard(message, db):
        return
    assert message.from_user is not None
    await db.ensure_user(message.from_user.id)
    await message.answer(texts.WELCOME, reply_markup=kb.start_kb())
    await message.answer("Меню всегда под рукой 👇", reply_markup=kb.main_menu())


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(texts.HELP, reply_markup=kb.main_menu())


@router.message(Command("rules"))
@router.message(F.text == kb.BTN_RULES)
async def cmd_rules(message: Message) -> None:
    await message.answer(texts.RULES, reply_markup=kb.main_menu())


@router.message(Command("me"))
@router.message(F.text == kb.BTN_PROFILE)
async def cmd_me(message: Message, db: Database) -> None:
    if not await _guard(message, db):
        return
    assert message.from_user is not None
    user = await db.ensure_user(message.from_user.id)
    await message.answer(_profile_text(user), reply_markup=kb.main_menu())


# ----------------------------------------------------------------- settings
@router.message(Command("settings"))
@router.message(F.text == kb.BTN_SETTINGS)
async def cmd_settings(message: Message, db: Database, state: FSMContext) -> None:
    await state.clear()
    if not await _guard(message, db):
        return
    assert message.from_user is not None
    user = await db.ensure_user(message.from_user.id)
    await message.answer(_settings_text(user), reply_markup=kb.settings_kb(user))


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("✖️ Действие отменено.", reply_markup=kb.main_menu())


@router.callback_query(F.data == "go:settings")
async def cb_settings(call: CallbackQuery, db: Database) -> None:
    if call.from_user is None:
        return
    user = await db.ensure_user(call.from_user.id)
    if call.message:
        await call.message.edit_text(_settings_text(user), reply_markup=kb.settings_kb(user))
    await call.answer()


@router.callback_query(F.data == "go:rules")
async def cb_rules(call: CallbackQuery) -> None:
    if call.message:
        await call.message.answer(texts.RULES)
    await call.answer()


@router.callback_query(F.data.startswith("set:gender:"))
async def cb_set_gender(call: CallbackQuery, db: Database) -> None:
    if call.from_user is None or call.data is None or call.message is None:
        return
    value = call.data.split(":")[2]
    if value not in ("m", "f", "any"):
        await call.answer("Некорректное значение", show_alert=True)
        return
    await db.update_user(call.from_user.id, gender=value)
    user = await db.ensure_user(call.from_user.id)
    await call.message.edit_text(_settings_text(user), reply_markup=kb.settings_kb(user))
    await call.answer(texts.SAVED)


@router.callback_query(F.data.startswith("set:pref:"))
async def cb_set_pref(call: CallbackQuery, db: Database) -> None:
    if call.from_user is None or call.data is None or call.message is None:
        return
    value = call.data.split(":")[2]
    if value not in ("m", "f", "any"):
        await call.answer("Некорректное значение", show_alert=True)
        return
    await db.update_user(call.from_user.id, pref_gender=value)
    user = await db.ensure_user(call.from_user.id)
    await call.message.edit_text(_settings_text(user), reply_markup=kb.settings_kb(user))
    await call.answer(texts.SAVED)


@router.callback_query(F.data == "set:age")
async def cb_set_age(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SettingsSG.age)
    if call.message:
        await call.message.answer(texts.ASK_AGE)
    await call.answer()


@router.message(StateFilter(SettingsSG.age), F.text, ~F.text.in_(kb.MENU_TEXTS))
async def save_age(message: Message, db: Database, state: FSMContext) -> None:
    if message.from_user is None or not message.text:
        return
    age = parse_age(message.text)
    if age is None:
        await message.answer(texts.BAD_AGE)
        return
    await db.update_user(message.from_user.id, age=age)
    await state.clear()
    user = await db.ensure_user(message.from_user.id)
    await message.answer("✅ Возраст сохранён.", reply_markup=kb.main_menu())
    await message.answer(_settings_text(user), reply_markup=kb.settings_kb(user))


@router.callback_query(F.data == "set:pref_age")
async def cb_set_pref_age(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SettingsSG.pref_age)
    if call.message:
        await call.message.answer(texts.ASK_AGE_PREF)
    await call.answer()


@router.message(StateFilter(SettingsSG.pref_age), F.text, ~F.text.in_(kb.MENU_TEXTS))
async def save_pref_age(message: Message, db: Database, state: FSMContext) -> None:
    if message.from_user is None or not message.text:
        return
    raw = message.text.replace("–", "-").replace("—", "-").strip()
    parts = [p.strip() for p in raw.split("-")]
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        await message.answer(texts.BAD_RANGE)
        return
    lo, hi = int(parts[0]), int(parts[1])
    if not (14 <= lo < hi <= 99):
        await message.answer(texts.BAD_RANGE)
        return
    await db.update_user(message.from_user.id, pref_age_min=lo, pref_age_max=hi)
    await state.clear()
    user = await db.ensure_user(message.from_user.id)
    await message.answer("✅ Фильтр по возрасту сохранён.", reply_markup=kb.main_menu())
    await message.answer(_settings_text(user), reply_markup=kb.settings_kb(user))


@router.callback_query(F.data == "set:interests")
async def cb_set_interests(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SettingsSG.interests)
    if call.message:
        await call.message.answer(texts.ASK_INTERESTS.format(limit=settings.max_interests))
    await call.answer()


@router.message(StateFilter(SettingsSG.interests), F.text, ~F.text.in_(kb.MENU_TEXTS))
async def save_interests(message: Message, db: Database, state: FSMContext) -> None:
    if message.from_user is None or not message.text:
        return
    items = parse_interests(message.text, settings.max_interests)
    if not items:
        await message.answer(texts.INTERESTS_EMPTY)
        return
    await db.update_user(message.from_user.id, interests=",".join(items))
    await state.clear()
    user = await db.ensure_user(message.from_user.id)
    await message.answer(
        texts.INTERESTS_SAVED.format(interests=", ".join(html.escape(i) for i in items)),
        reply_markup=kb.main_menu(),
    )
    await message.answer(_settings_text(user), reply_markup=kb.settings_kb(user))


# --------------------------------------------------------------------- search
@router.message(Command("search"))
@router.message(F.text == kb.BTN_SEARCH)
async def cmd_search(message: Message, db: Database, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    if not await _guard(message, db):
        return
    await run_search(message, db, bot)


@router.callback_query(F.data == "go:search")
async def cb_search(call: CallbackQuery, db: Database, bot: Bot) -> None:
    if call.from_user is None:
        return
    banned, reason = await db.is_banned(call.from_user.id)
    if banned:
        await call.answer(f"⛔️ Доступ ограничен: {reason}", show_alert=True)
        return
    result = await service.do_search(db, call.from_user.id)
    if result.status == "matched" and result.partner and result.chat_id:
        await call.answer("Собеседник найден!")
        await service.notify_match(
            bot, db, result.chat_id, call.from_user.id,
            int(result.partner["user_id"]), result.strict,
        )
    elif result.status == "queued":
        await call.answer("Вы в очереди")
        if call.message:
            await call.message.answer(texts.NO_PARTNER, reply_markup=kb.main_menu())
    else:
        await call.answer("Вы уже в чате или в поиске", show_alert=True)


@router.message(Command("next"))
@router.message(F.text == kb.BTN_NEXT)
async def cmd_next(message: Message, db: Database, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    if not await _guard(message, db):
        return
    assert message.from_user is not None
    chat = await service.close_chat_and_notify(bot, db, message.from_user.id, by_user=False)
    if chat:
        await message.answer("⏭ Чат завершён. Ищу нового собеседника…")
    await run_search(message, db, bot)


@router.message(Command("stop"))
@router.message(F.text == kb.BTN_STOP)
async def cmd_stop(message: Message, db: Database, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    if not await _guard(message, db):
        return
    assert message.from_user is not None
    if await db.in_queue(message.from_user.id):
        await db.leave_queue(message.from_user.id)
        await message.answer(texts.QUEUE_LEFT, reply_markup=kb.main_menu())
        return
    chat = await service.close_chat_and_notify(bot, db, message.from_user.id)
    if chat:
        return
    await message.answer(texts.NOT_IN_CHAT, reply_markup=kb.main_menu())


# --------------------------------------------------------------------- report
@router.message(Command("report"))
@router.message(F.text == kb.BTN_REPORT)
async def cmd_report(message: Message, db: Database) -> None:
    if not await _guard(message, db):
        return
    assert message.from_user is not None
    chat = await db.active_chat(message.from_user.id)
    if not chat:
        await message.answer(texts.REPORT_NO_CHAT)
        return
    await message.answer(texts.REPORT_ASK, reply_markup=kb.report_kb())


@router.callback_query(F.data == "rep:cancel")
async def cb_report_cancel(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if call.message:
        await call.message.edit_text("Жалоба отменена.")
    await call.answer()


@router.callback_query(F.data.startswith("rep:"))
async def cb_report_reason(call: CallbackQuery, db: Database, state: FSMContext) -> None:
    if call.from_user is None or call.data is None:
        return
    reason = call.data.split(":", 1)[1]
    if reason not in kb.REPORT_REASONS:
        await call.answer("Некорректная причина", show_alert=True)
        return
    if reason == "other":
        await state.set_state(ReportSG.comment)
        if call.message:
            await call.message.answer(
                "✍️ Опишите проблему одним сообщением. Оно уйдёт только администраторам."
            )
        await call.answer()
        return
    chat = await db.active_chat(call.from_user.id)
    if not chat:
        await call.answer(texts.REPORT_NO_CHAT, show_alert=True)
        return
    await _submit_report(call, db, reason, comment=None)
    await state.clear()


async def _submit_report(
    call: CallbackQuery, db: Database, reason: str, comment: str | None
) -> None:
    from .chat import send_report_to_admins  # локальный импорт против цикла

    assert call.from_user is not None
    chat = await db.active_chat(call.from_user.id)
    if not chat:
        await call.answer(texts.REPORT_NO_CHAT, show_alert=True)
        return
    target_id = await db.partner_of(chat, call.from_user.id)
    report_id = await db.add_report(
        reporter_id=call.from_user.id,
        target_id=target_id,
        reason=reason,
        chat_id=int(chat["id"]),
        comment=comment,
    )
    await send_report_to_admins(
        call.bot, db, reporter_id=call.from_user.id, target_id=target_id,
        chat_id=int(chat["id"]), reason=reason, comment=comment, report_id=report_id,
    )
    if call.message:
        await call.message.edit_text(texts.REPORT_SENT)
    await call.answer("Жалоба отправлена")


@router.message(StateFilter(ReportSG.comment), F.text, ~F.text.in_(kb.MENU_TEXTS))
async def save_report_comment(message: Message, db: Database, state: FSMContext) -> None:
    if message.from_user is None:
        return
    from .chat import send_report_to_admins

    chat = await db.active_chat(message.from_user.id)
    if not chat:
        await state.clear()
        await message.answer(texts.REPORT_NO_CHAT)
        return
    target_id = await db.partner_of(chat, message.from_user.id)
    comment = (message.text or "")[:500]
    report_id = await db.add_report(
        reporter_id=message.from_user.id,
        target_id=target_id,
        reason="other",
        chat_id=int(chat["id"]),
        comment=comment,
    )
    await send_report_to_admins(
        message.bot, db, reporter_id=message.from_user.id, target_id=target_id,
        chat_id=int(chat["id"]), reason="other", comment=comment, report_id=report_id,
    )
    await state.clear()
    await message.answer(texts.REPORT_SENT, reply_markup=kb.main_menu())
