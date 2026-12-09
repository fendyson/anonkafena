"""Проверка маршрутизации aiogram без реального Telegram: python tests/routing_test.py"""
from __future__ import annotations

import asyncio
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.methods import CopyMessage, SendMessage  # noqa: E402
from aiogram.types import CallbackQuery, Chat, Message, Update, User  # noqa: E402

from db import Database  # noqa: E402
from config import settings as cfg  # noqa: E402
from handlers import routers  # noqa: E402


class DummySession(BaseSession):
    """Перехватывает вызовы Telegram API, ничего не отправляя в сеть."""

    def __init__(self) -> None:
        super().__init__()
        self.requests: list[object] = []

    async def make_request(self, bot, method, timeout=None):  # type: ignore[override]
        self.requests.append(method)
        return True

    async def stream_content(self, *args, **kwargs):  # type: ignore[override]
        yield b""

    async def close(self) -> None:
        pass


_counter = 0


def make_update(user_id: int, text: str) -> Update:
    global _counter
    _counter += 1
    return Update(
        update_id=_counter,
        message=Message(
            message_id=_counter,
            date=int(time.time()),
            chat=Chat(id=user_id, type="private"),
            from_user=User(id=user_id, is_bot=False, first_name=f"U{user_id}"),
            text=text,
        ),
    )


def sent_texts(session: DummySession) -> list[str]:
    out: list[str] = []
    for req in session.requests:
        if isinstance(req, SendMessage):
            out.append(req.text or "")
        elif isinstance(req, CopyMessage) and req.caption:
            out.append(req.caption)
    return out


def make_callback(user_id: int, data: str) -> Update:
    global _counter
    _counter += 1
    return Update(
        update_id=_counter,
        callback_query=CallbackQuery(
            id=str(_counter),
            from_user=User(id=user_id, is_bot=False, first_name=f"U{user_id}"),
            chat_instance="test",
            data=data,
            message=Message(
                message_id=_counter,
                date=int(time.time()),
                chat=Chat(id=user_id, type="private"),
                text="…",
            ),
        ),
    )


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "test.db")
        await db.connect()
        try:
            await db.ensure_user(1)
            await db.ensure_user(2)
            await db.update_user(1, gender="m", age=25, interests="музыка")
            await db.update_user(2, gender="f", age=24, interests="музыка")

            session = DummySession()
            bot = Bot(
                token="42:TEST",
                session=session,
                default=DefaultBotProperties(parse_mode=ParseMode.HTML),
            )
            dp = Dispatcher()
            dp["db"] = db
            for router in routers:
                dp.include_router(router)

            await dp.feed_update(bot, make_update(1, "/start"))
            assert any("Добро пожаловать" in t for t in sent_texts(session))

            await dp.feed_update(bot, make_update(1, "/search"))
            assert await db.in_queue(1)
            await dp.feed_update(bot, make_update(2, "/search"))
            assert await db.active_chat(1) is not None
            assert any("Собеседник найден" in t for t in sent_texts(session))

            # Обычное сообщение пересылается собеседнику
            await dp.feed_update(bot, make_update(1, "привет, как дела?"))
            copies = [r for r in session.requests if isinstance(r, CopyMessage)]
            sends = [r for r in session.requests if isinstance(r, SendMessage)]
            assert copies == []  # текст уходит через send_message
            assert any(r.text == "привет, как дела?" for r in sends)

            # Ссылка блокируется и даёт страйк
            await dp.feed_update(bot, make_update(1, "заходи https://spam.example"))
            user = await db.get_user(1)
            assert user and user["strikes"] == 1, user

            # FSM настроек: кнопка → ввод возраста
            await dp.feed_update(bot, make_update(1, "/settings"))
            await dp.feed_update(bot, make_callback(1, "set:age"))
            await dp.feed_update(bot, make_update(1, "30"))
            user = await db.get_user(1)
            assert user and user["age"] == 30, user

            # Жалоба через инлайн-кнопку
            await dp.feed_update(bot, make_update(1, "/report"))
            await dp.feed_update(bot, make_callback(1, "rep:spam"))
            reports = await db.open_reports()
            assert len(reports) == 1 and reports[0]["target_id"] == 2, reports

            # Админ банит по жалобе
            object.__setattr__(cfg, "admin_ids", (1,))
            await dp.feed_update(
                bot, make_callback(1, f"mod:ban:{reports[0]['id']}:2")
            )
            target = await db.get_user(2)
            assert target and target["banned"] == 1, target
            assert await db.active_chat(1) is None
            assert await db.open_reports() == []

            # /stop завершает чат
            await dp.feed_update(bot, make_update(1, "/stop"))
            assert await db.active_chat(1) is None

            await bot.session.close()
        finally:
            await db.close()
        print("Routing test passed")


if __name__ == "__main__":
    asyncio.run(main())