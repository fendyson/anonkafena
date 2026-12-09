"""Проверка доступа к Telegram Bot API: python check_net.py"""
from __future__ import annotations

import asyncio
import sys

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError

from config import settings


async def main() -> None:
    if not settings.token:
        print("BOT_TOKEN не задан в .env")
        sys.exit(1)

    session = None
    if settings.proxy_url or settings.bot_api_base:
        from aiogram.client.telegram import TelegramAPIServer

        kwargs: dict = {}
        if settings.proxy_url:
            kwargs["proxy"] = settings.proxy_url
        if settings.bot_api_base:
            kwargs["api"] = TelegramAPIServer.from_base(settings.bot_api_base)
        session = AiohttpSession(**kwargs)
    bot = Bot(token=settings.token, session=session, default=DefaultBotProperties())
    try:
        me = await bot.get_me()
        print(f"OK: @{me.username} (id {me.id})")
        if settings.bot_api_base:
            print(f"через релей: {settings.bot_api_base}")
        if settings.proxy_url:
            print(f"через прокси: {settings.proxy_url.split('@')[-1]}")
    except TelegramNetworkError as exc:
        print("НЕТ СВЯЗИ с api.telegram.org")
        print(f"  {type(exc).__name__}: {str(exc)[:160]}")
        print("  Включите VPN или укажите PROXY_URL в .env")
    except TelegramAPIError as exc:
        print(f"Telegram ответил ошибкой: {type(exc).__name__}: {exc}")
        print("  Скорее всего неверный BOT_TOKEN")
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
