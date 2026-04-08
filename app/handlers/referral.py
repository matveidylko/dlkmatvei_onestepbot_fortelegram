"""
referral.py — Реферальная система
/ref — показать свою реферальную ссылку и статистику
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.services.referral_service import get_or_create_referral_code, get_referral_stats

router = Router()


@router.message(Command("ref"))
async def cmd_ref(message: Message) -> None:
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = result.scalar_one_or_none()
        if not user:
            await message.answer("Сначала запусти бота: /start")
            return
        code = await get_or_create_referral_code(session, user)
        stats = await get_referral_stats(session, user)

    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Главное меню", callback_data="back:main")

    await message.answer(
        f"👥 <b>Реферальная программа</b>\n\n"
        f"Приглашай друзей — получай <b>7 дней Premium</b> за каждого!\n\n"
        f"🔗 Твоя ссылка:\n<code>{stats['link']}</code>\n\n"
        f"📊 Приглашено друзей: <b>{stats['total']}</b>\n"
        f"🏆 Твой код: <code>{code}</code>",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "menu:ref")
async def menu_ref(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = result.scalar_one_or_none()
        if not user:
            await callback.answer("Сначала /start")
            return
        code = await get_or_create_referral_code(session, user)
        stats = await get_referral_stats(session, user)

    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Назад", callback_data="back:main")

    await callback.message.edit_text(
        f"👥 <b>Реферальная программа</b>\n\n"
        f"Приглашай друзей — получай <b>7 дней Premium</b> за каждого!\n\n"
        f"🔗 Твоя ссылка:\n<code>{stats['link']}</code>\n\n"
        f"📊 Приглашено друзей: <b>{stats['total']}</b>\n"
        f"🏆 Твой код: <code>{code}</code>",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()