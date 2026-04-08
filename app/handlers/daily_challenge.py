"""
daily_challenge.py — Рандомный вызов дня от ИИ (Premium фишка)
/challenge — получить абсурдный/интересный вызов на день
Новый вызов каждый день, результат можно отметить выполненным
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
import httpx
from datetime import date
from sqlalchemy import select

from app.config import settings
from app.database.models import User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.middlewares.premium import can_use_briefing, kb_upgrade

router = Router()

# Кэш: tg_id -> (date, challenge_text)
_challenge_cache: dict[int, tuple[date, str]] = {}

CHALLENGE_CATEGORIES = [
    "абсурдный и смешной",
    "философский",
    "творческий",
    "физический",
    "социальный",
    "продуктивный",
    "медитативный",
]


def kb_challenge(done: bool = False):
    b = InlineKeyboardBuilder()
    if not done:
        b.button(text="✅ Выполнил!",        callback_data="challenge:done")
        b.button(text="🔄 Другой вызов",     callback_data="challenge:new")
    else:
        b.button(text="🔄 Новый вызов",      callback_data="challenge:new")
    b.button(text="◀️ Меню",                 callback_data="back:main")
    b.adjust(2, 1)
    return b.as_markup()


@router.message(Command("challenge"))
async def cmd_challenge(message: Message):
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
    if not user:
        await message.answer("Сначала /start"); return
    ok, msg = await can_use_briefing(user)
    if not ok:
        await message.answer(
            "🎲 <b>Вызов дня — функция Premium</b>\n\nКаждый день абсурдный или крутой вызов от ИИ!",
            reply_markup=kb_upgrade(), parse_mode="HTML"
        ); return
    await _send_challenge(message, user)


@router.callback_query(F.data == "menu:challenge")
async def menu_challenge(callback: CallbackQuery):
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
    if not user:
        await callback.answer(); return
    ok, msg = await can_use_briefing(user)
    if not ok:
        await callback.message.edit_text(
            "🎲 <b>Вызов дня — функция Premium</b>",
            reply_markup=kb_upgrade(), parse_mode="HTML"
        ); await callback.answer(); return
    await _send_challenge(callback.message, user, edit=True)
    await callback.answer()


@router.callback_query(F.data == "challenge:new")
async def challenge_new(callback: CallbackQuery):
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
    # Сбрасываем кэш чтобы получить новый
    _challenge_cache.pop(callback.from_user.id, None)
    await _send_challenge(callback.message, user, edit=True)
    await callback.answer()


@router.callback_query(F.data == "challenge:done")
async def challenge_done(callback: CallbackQuery):
    import random
    reactions = [
        "🔥 Легенда! Ты сделал это!",
        "💪 Уважение. Не каждый осмелится.",
        "🎉 Выполнено! Ты победил здравый смысл.",
        "🏆 Вызов принят и побеждён!",
        "😂 Ты серьёзно это сделал? Браво!",
    ]
    await callback.message.edit_text(
        f"{random.choice(reactions)}\n\n"
        "Хочешь ещё один вызов?",
        reply_markup=kb_challenge(done=True)
    )
    await callback.answer("✅ Засчитано!")


async def _send_challenge(message: Message, user: User, edit: bool = False):
    today = date.today()
    tg_id = user.telegram_id
    lang  = getattr(user, "language", "ru")
    name  = user.name or "чемпион"

    # Используем кэш (один вызов в день)
    if tg_id in _challenge_cache:
        cached_date, cached_text = _challenge_cache[tg_id]
        if cached_date == today:
            text = f"🎲 <b>Твой вызов на сегодня, {name}:</b>\n\n{cached_text}"
            if edit:
                await message.edit_text(text, reply_markup=kb_challenge(), parse_mode="HTML")
            else:
                await message.answer(text, reply_markup=kb_challenge(), parse_mode="HTML")
            return

    # Генерируем новый
    import random
    category = random.choice(CHALLENGE_CATEGORIES)
    thinking = await message.answer("🎲 Генерирую вызов...") if not edit else None
    if edit:
        await message.edit_text("🎲 Генерирую вызов...")

    challenge = await _generate_challenge(user, category, lang)
    _challenge_cache[tg_id] = (today, challenge)

    text = f"🎲 <b>Твой вызов на сегодня, {name}:</b>\n\n{challenge}\n\n<i>Категория: {category}</i>"

    if thinking:
        await thinking.delete()
        await message.answer(text, reply_markup=kb_challenge(), parse_mode="HTML")
    else:
        await message.edit_text(text, reply_markup=kb_challenge(), parse_mode="HTML")


async def _generate_challenge(user: User, category: str, lang: str) -> str:
    lang_map = {"ru": "русском", "by": "белорусском", "en": "English"}
    lang_str = lang_map.get(lang, "русском")
    name = user.name or "пользователь"
    purpose = user.purpose or "other"

    prompt = (
        f"Придумай один {category} вызов на день для {name}.\n"
        f"Вызов должен быть конкретным, выполнимым за день, немного необычным или смешным.\n"
        f"Контекст пользователя: {purpose}.\n"
        f"Примеры хороших вызовов:\n"
        f"- Весь день отвечай на вопросы только вопросами\n"
        f"- Сделай 10 приседаний каждый раз когда открываешь соцсети\n"
        f"- Напиши письмо себе из будущего через 5 лет\n"
        f"- Целый час не используй телефон — только бумага и ручка\n\n"
        f"Ответь на {lang_str} языке. Только текст вызова, без вступлений."
    )
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 150, "temperature": 0.95,
                }
            )
            return r.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return "Весь день здоровайся с незнакомцами первым 👋"