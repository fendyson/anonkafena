from __future__ import annotations

import asyncio
import logging
import sys
from typing import Awaitable, Callable, TypeVar

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError
from aiogram.types import BotCommand, ErrorEvent

from config import settings
from db import Database
from handlers import routers

log = logging.getLogger(__name__)
T = TypeVar("T")

COMMANDS = [
    BotCommand(command="search", description="Найти собеседника"),
    BotCommand(command="next", description="Сменить собеседника"),
    BotCommand(command="stop", description="Завершить чат"),
    BotCommand(command="settings", description="Настройки поиска"),
    BotCommand(command="me", description="Мой профиль"),
    BotCommand(command="rules", description="Правила чата"),
    BotCommand(command="report", description="Пожаловаться"),
    BotCommand(command="help", description="Справка"),
]


async def with_retry(
    action: Callable[[], Awaitable[T]],
    label: str,
    attempts: int = 20,
    delay: float = 5.0,
) -> T:
    """Повторяет запрос к Telegram, пока не восстановится связь (прокси бывает нестабильным)."""
    for attempt in range(1, attempts + 1):
        try:
            return await action()
        except Exception as exc:  # noqa: BLE001
            # Ошибки самого Telegram (неверный токен и т.п.) повторять бессмысленно
            if isinstance(exc, TelegramAPIError) and not isinstance(exc, TelegramNetworkError):
                raise
            log.warning(
                "%s: попытка %d/%d не удалась (%s: %s)",
                label, attempt, attempts, type(exc).__name__, str(exc)[:120],
            )
            if attempt == attempts:
                raise
            await asyncio.sleep(delay)
    raise RuntimeError("unreachable")


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )
    if not settings.token:
        sys.exit("BOT_TOKEN не задан. Скопируйте .env.example в .env и укажите токен.")

    db = Database(settings.db_file)
    await db.connect()

    session = None
    if settings.proxy_url or settings.bot_api_base:
        from aiogram.client.telegram import TelegramAPIServer

        session_kwargs: dict = {"timeout": 30}
        if settings.proxy_url:
            session_kwargs["proxy"] = settings.proxy_url
        if settings.bot_api_base:
            session_kwargs["api"] = TelegramAPIServer.from_base(settings.bot_api_base)
            log.info("Using Bot API base: %s", settings.bot_api_base)
        session = AiohttpSession(**session_kwargs)
    if settings.proxy_url:
        log.info("Using proxy: %s", settings.proxy_url.split("@")[-1])

    bot = Bot(
        token=settings.token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp["db"] = db
    for router in routers:
        dp.include_router(router)

    @dp.errors()
    async def on_error(event: ErrorEvent):  # pragma: no cover
        log.exception("Unhandled update error: %s", event.exception)

    try:
        me = await with_retry(bot.me, "getMe")
        log.info("Подключён к Telegram как @%s (id=%s)", me.username, me.id)
        await with_retry(lambda: bot.set_my_commands(COMMANDS), "set_my_commands")
        await with_retry(lambda: bot.delete_webhook(drop_pending_updates=True), "delete_webhook")
        log.info("Bot started. Admins: %s", settings.admin_ids or "не заданы")

        while True:
            try:
                timeout = settings.polling_timeout or (5 if settings.bot_api_base else 30)
                await dp.start_polling(
                    bot,
                    polling_timeout=timeout,
                    allowed_updates=dp.resolve_used_update_types(),
                )
                break
            except Exception as exc:  # noqa: BLE001
                if isinstance(exc, TelegramAPIError) and not isinstance(exc, TelegramNetworkError):
                    raise
                log.warning("Polling прерван (%s), перезапуск через 5 с…", str(exc)[:120])
                await asyncio.sleep(5)
    finally:
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
