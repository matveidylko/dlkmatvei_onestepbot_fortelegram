"""
rate_limit.py — защита от спама и флуда

Лимит: 30 событий в 60 секунд на пользователя.
При превышении — молчаливое игнорирование (не отвечаем спамеру).
Администраторы исключены из лимита.
"""
import time
from collections import defaultdict
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

from app.config import settings

RATE_LIMIT   = 30   # событий
RATE_WINDOW  = 60   # секунд
BAN_DURATION = 300  # секунд молчания после превышения


class RateLimitMiddleware(BaseMiddleware):
    def __init__(self):
        self._counts:    dict[int, list[float]] = defaultdict(list)
        self._throttled: dict[int, float]       = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event:   TelegramObject,
        data:    dict[str, Any],
    ) -> Any:
        # Получаем user_id из update
        update: Update = data.get("event_update") or event
        user_id = None
        if hasattr(update, "message") and update.message:
            user_id = update.message.from_user.id if update.message.from_user else None
        elif hasattr(update, "callback_query") and update.callback_query:
            user_id = update.callback_query.from_user.id

        if not user_id:
            return await handler(event, data)

        # Админы без лимита
        if user_id in (settings.ADMIN_IDS or []):
            return await handler(event, data)

        now = time.time()

        # Проверяем временную блокировку
        throttle_until = self._throttled.get(user_id, 0)
        if now < throttle_until:
            return  # молчим

        # Очищаем старые события за пределами окна
        window_start = now - RATE_WINDOW
        self._counts[user_id] = [t for t in self._counts[user_id] if t > window_start]
        self._counts[user_id].append(now)

        if len(self._counts[user_id]) > RATE_LIMIT:
            self._throttled[user_id] = now + BAN_DURATION
            self._counts[user_id].clear()
            # Один раз предупреждаем
            try:
                bot = data.get("bot")
                chat_id = None
                if hasattr(update, "message") and update.message:
                    chat_id = update.message.chat.id
                elif hasattr(update, "callback_query") and update.callback_query:
                    chat_id = update.callback_query.message.chat.id
                if bot and chat_id:
                    await bot.send_message(
                        chat_id,
                        f"⏳ Слишком много запросов. Подожди {BAN_DURATION // 60} мин."
                    )
            except Exception:
                pass
            return

        return await handler(event, data)