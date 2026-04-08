"""
access.py — Middlewares

1. BanMiddleware      — блокирует забаненных пользователей
2. ThrottleMiddleware — антиспам (1 запрос/сек)
3. UserMiddleware     — подставляет user в data хендлеров
"""
import time
from collections import defaultdict
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory


class BanMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        tg_id = getattr(getattr(event, "from_user", None), "id", None)
        if tg_id:
            async with async_session_factory() as session:
                status = await session.scalar(
                    select(User.subscription_status).where(User.telegram_id == tg_id)
                )
                if status == "banned":
                    return
        return await handler(event, data)


class ThrottleMiddleware(BaseMiddleware):
    def __init__(self, rate: float = 1.0):
        self._last: dict[int, float] = defaultdict(float)
        self._rate = rate

    async def __call__(self, handler, event, data):
        tg_id = getattr(getattr(event, "from_user", None), "id", None)
        if tg_id:
            now = time.monotonic()
            if now - self._last[tg_id] < self._rate:
                if isinstance(event, CallbackQuery):
                    await event.answer("⏳ Не так быстро!")
                return
            self._last[tg_id] = now
        return await handler(event, data)


class UserMiddleware(BaseMiddleware):
    """Кладёт объект User в data["user"] для всех хендлеров."""
    async def __call__(self, handler, event, data):
        tg_id = getattr(getattr(event, "from_user", None), "id", None)
        if tg_id:
            async with async_session_factory() as session:
                result = await session.execute(select(User).where(User.telegram_id == tg_id))
                data["user"] = result.scalar_one_or_none()
        else:
            data["user"] = None
        return await handler(event, data)