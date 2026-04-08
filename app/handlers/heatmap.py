"""
heatmap.py — Тепловая карта активности

/heatmap или кнопка в статистике — отправляет PNG GitHub-стиля.
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory
from app.services.heatmap_service import generate_heatmap

router = Router()


@router.message(Command("heatmap"))
async def cmd_heatmap(message: Message) -> None:
    await _send_heatmap(message, is_msg=True)


@router.callback_query(F.data == "menu:heatmap")
async def menu_heatmap(callback: CallbackQuery) -> None:
    await _send_heatmap(callback)
    await callback.answer()


async def _send_heatmap(event, is_msg: bool = False) -> None:
    tg_id = event.from_user.id
    chat_id = event.chat.id if is_msg else event.message.chat.id
    bot = event.bot if is_msg else event.message.bot

    thinking = await bot.send_message(chat_id, "📊 Генерирую тепловую карту…")

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == tg_id))
        user = r.scalar_one_or_none()
        if not user:
            await thinking.delete()
            return
        try:
            buf = await generate_heatmap(session, user)
        except Exception as e:
            await thinking.delete()
            await bot.send_message(chat_id, f"⚠️ Ошибка генерации карты: {e}")
            return

    b = InlineKeyboardBuilder()
    b.button(text="🔄 Обновить",   callback_data="menu:heatmap")
    b.button(text="📊 Статистика", callback_data="menu:stats")
    b.button(text="◀️ Меню",      callback_data="back:main")
    b.adjust(2, 1)

    await thinking.delete()
    await bot.send_photo(
        chat_id,
        photo=BufferedInputFile(buf.read(), filename="heatmap.png"),
        caption="📊 <b>Тепловая карта активности</b> — 52 недели",
        reply_markup=b.as_markup(),
        parse_mode="HTML",
    )