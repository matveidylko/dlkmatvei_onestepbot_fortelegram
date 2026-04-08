"""
error_handler.py — Глобальный обработчик ошибок

Перехватывает:
- TelegramBadRequest (query too old) — тихо игнорирует
- TelegramForbiddenError — пользователь заблокировал бота
- Все остальные — логирует и отправляет friendly сообщение
"""
import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import CallbackQuery, Message, Update

logger = logging.getLogger(__name__)


class GlobalErrorMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[Update, dict[str, Any]], Awaitable[Any]],
        event: Update,
        data: dict[str, Any],
    ) -> Any:
        try:
            return await handler(event, data)
        except TelegramBadRequest as e:
            if "query is too old" in str(e) or "query ID is invalid" in str(e):
                # Устаревший callback — игнорируем тихо
                return
            if "message is not modified" in str(e):
                # Пытаемся отредактировать то же самое — игнорируем
                return
            if "message to edit not found" in str(e):
                return
            logger.warning(f"TelegramBadRequest: {e}")
        except TelegramForbiddenError:
            # Пользователь заблокировал бота
            logger.info("User blocked the bot")
        except Exception as e:
            logger.error(f"Unhandled exception: {e}", exc_info=True)
            # Пытаемся уведомить пользователя
            try:
                if hasattr(event, 'message') and event.message:
                    await event.message.answer("⚠️ Что-то пошло не так. Попробуй ещё раз.")
                elif hasattr(event, 'callback_query') and event.callback_query:
                    await event.callback_query.answer("⚠️ Ошибка. Попробуй ещё раз.", show_alert=True)
            except Exception:
                pass