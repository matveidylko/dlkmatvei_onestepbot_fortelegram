"""
language.py — Смена языка интерфейса

Поддерживаемые языки: ru / by / en
Доступно из Настроек → 🌐 Язык
"""
from aiogram import F, Router
from aiogram.types import CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory

router = Router()

LANGUAGES = {
    "ru": "🇷🇺 Русский",
    "by": "🇧🇾 Беларуская",
    "en": "🇬🇧 English",
}


def kb_language():
    b = InlineKeyboardBuilder()
    for code, label in LANGUAGES.items():
        b.button(text=label, callback_data=f"set_lang:{code}")
    b.button(text="◀️ Назад", callback_data="menu:settings")
    b.adjust(1)
    return b.as_markup()


@router.callback_query(F.data == "menu:language")
async def show_language(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
    current = getattr(user, "language", "ru") if user else "ru"
    current_label = LANGUAGES.get(current, current)

    await callback.message.edit_text(
        f"🌐 <b>Язык интерфейса</b>\n\nСейчас: <b>{current_label}</b>",
        reply_markup=kb_language(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("set_lang:"))
async def set_language(callback: CallbackQuery) -> None:
    lang = callback.data.split(":")[1]
    if lang not in LANGUAGES:
        await callback.answer("Неизвестный язык"); return

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        user.language = lang
        await session.commit()

    label = LANGUAGES[lang]
    await callback.message.edit_text(
        f"✅ Язык изменён: <b>{label}</b>",
        reply_markup=kb_language(),
        parse_mode="HTML"
    )
    await callback.answer(f"✅ {label}")