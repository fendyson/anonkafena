from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

BTN_SEARCH = "🔍 Поиск"
BTN_NEXT = "⏭ Следующий"
BTN_STOP = "⏹ Стоп"
BTN_REPORT = "🚩 Жалоба"
BTN_SETTINGS = "⚙️ Настройки"
BTN_RULES = "📖 Правила"
BTN_PROFILE = "👤 Профиль"

MENU_TEXTS = frozenset(
    {BTN_SEARCH, BTN_NEXT, BTN_STOP, BTN_REPORT, BTN_SETTINGS, BTN_RULES, BTN_PROFILE}
)

REPORT_REASONS = {
    "spam": "Спам / реклама",
    "profanity": "Мат / оскорбления",
    "link": "Ссылки / призывы уйти",
    "adult": "Контент 18+",
    "scam": "Мошенничество",
    "other": "Другое",
}


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_SEARCH), KeyboardButton(text=BTN_NEXT)],
            [KeyboardButton(text=BTN_STOP), KeyboardButton(text=BTN_REPORT)],
            [KeyboardButton(text=BTN_SETTINGS), KeyboardButton(text=BTN_RULES)],
            [KeyboardButton(text=BTN_PROFILE)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Сообщение собеседнику…",
    )


def start_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔍 Найти собеседника", callback_data="go:search")],
            [
                InlineKeyboardButton(text="⚙️ Настройки", callback_data="go:settings"),
                InlineKeyboardButton(text="📖 Правила", callback_data="go:rules"),
            ],
        ]
    )


def report_kb() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=label, callback_data=f"rep:{key}")]
        for key, label in REPORT_REASONS.items()
    ]
    rows.append([InlineKeyboardButton(text="✖️ Отмена", callback_data="rep:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def settings_kb(user: dict) -> InlineKeyboardMarkup:
    def mark(value: str, current: str) -> str:
        return f"• {value} •" if value == current else value

    gender = user.get("gender") or "any"
    pref = user.get("pref_gender") or "any"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=f"Мой пол: {mark('m', gender)}", callback_data="set:gender:m"),
                InlineKeyboardButton(text=mark("f", gender), callback_data="set:gender:f"),
                InlineKeyboardButton(text=mark("any", gender), callback_data="set:gender:any"),
            ],
            [InlineKeyboardButton(text="🎂 Изменить возраст", callback_data="set:age")],
            [
                InlineKeyboardButton(text=f"Искать: {mark('m', pref)}", callback_data="set:pref:m"),
                InlineKeyboardButton(text=mark("f", pref), callback_data="set:pref:f"),
                InlineKeyboardButton(text=mark("any", pref), callback_data="set:pref:any"),
            ],
            [InlineKeyboardButton(text="🎚 Возраст собеседника", callback_data="set:pref_age")],
            [InlineKeyboardButton(text="🎯 Интересы", callback_data="set:interests")],
            [InlineKeyboardButton(text="🔍 Начать поиск", callback_data="go:search")],
        ]
    )


def admin_report_kb(report_id: int, target_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⛔️ Забанить", callback_data=f"mod:ban:{report_id}:{target_id}"
                ),
                InlineKeyboardButton(
                    text="7 дней", callback_data=f"mod:ban7:{report_id}:{target_id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="✅ Жалоба необоснована", callback_data=f"mod:reject:{report_id}:{target_id}"
                )
            ],
        ]
    )
