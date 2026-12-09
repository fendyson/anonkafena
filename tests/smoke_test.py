"""Быстрая проверка логики без Telegram: python tests/smoke_test.py"""
from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db import Database  # noqa: E402
from moderation import check_message  # noqa: E402
from service import do_search  # noqa: E402


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(Path(tmp) / "test.db")
        await db.connect()

        # Регистрация и настройка профилей
        await db.ensure_user(1)
        await db.ensure_user(2)
        await db.ensure_user(3)
        await db.update_user(1, gender="m", age=25, interests="музыка,игры")
        await db.update_user(2, gender="f", age=23, interests="музыка,кино")
        await db.update_user(3, gender="m", age=40, interests="спорт")
        await db.update_user(1, pref_gender="f", pref_age_min=20, pref_age_max=30)

        # В очереди двое, третий ищет — должен найтись подходящий (2)
        await db.join_queue(2)
        await db.join_queue(3)
        res = await do_search(db, 1)
        assert res.status == "matched", res.status
        assert res.partner and res.partner["user_id"] == 2, res.partner
        assert res.strict is True
        assert res.chat_id

        # Повторный поиск запрещён — пользователь уже в чате
        assert (await do_search(db, 1)).status == "already_chat"

        # Завершение чата освобождает обоих
        await db.end_chat(res.chat_id, ended_by=1)
        assert await db.active_chat(1) is None
        assert await db.active_chat(2) is None

        # Очередь: поиск без подходящих по строгим фильтрам отдаёт relaxed-пару
        await db.update_user(1, pref_gender="m", pref_age_min=50, pref_age_max=60)
        await db.join_queue(3)
        res2 = await do_search(db, 1)
        assert res2.status == "matched" and res2.strict is False, res2

        # Модерация
        assert check_message("привет, как дела?").allowed
        assert not check_message("заходи на https://spam.example").allowed
        assert not check_message("купи крипту t.me/scam").allowed
        assert not check_message("ты пидор").allowed
        masked = check_message("пиши на +7 999 123-45-67 или @username_test")
        assert masked.allowed and "phone" in masked.masked and "username" in masked.masked
        assert "+7" not in masked.text and "@username_test" not in masked.text

        # Жалобы и статистика
        rid = await db.add_report(1, 2, "spam", chat_id=res.chat_id)
        assert (await db.open_reports())[0]["id"] == rid
        await db.resolve_report(rid, "rejected")
        assert await db.open_reports() == []
        stats = await db.stats()
        assert stats["users"] == 3 and stats["chats_total"] == 2, stats

        await db.close()
        print("Smoke test passed")


if __name__ == "__main__":
    asyncio.run(main())
