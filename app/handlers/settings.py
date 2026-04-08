"""
settings.py — Настройки профиля
Изменить: имя, стиль общения, часовой пояс, цель
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User, UserStyle
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()

STYLE_LABELS = {
    "soft":      "🤗 Мягкий",
    "neutral":   "😐 Нейтральный",
    "hard":      "💪 Жёсткий",
    "hard_plus": "🔞 18+ без цензуры",
}
PURPOSE_LABELS = {
    "study":    "📚 Учёба",
    "work":     "💼 Работа",
    "self_dev": "🌱 Саморазвитие",
    "chaos":    "🌀 Навести порядок",
    "other":    "✨ Другое",
}
TIMEZONE_LABELS = {
    "utc3":  "🏙 Москва (UTC+3)",
    "utc5":  "🏔 Екатеринбург (UTC+5)",
    "utc7":  "🌲 Новосибирск (UTC+7)",
    "utc8":  "🦅 Иркутск (UTC+8)",
    "utc10": "🌊 Владивосток (UTC+10)",
    "utc0":  "🌍 UTC+0",
}


class SettingsStates(StatesGroup):
    editing_name     = State()


def kb_settings(user: User):
    builder = InlineKeyboardBuilder()
    builder.button(text="✏️ Изменить имя",   callback_data="set:name")
    builder.button(text="🎭 Стиль общения",   callback_data="set:style")
    builder.button(text="🎯 Цель",            callback_data="set:purpose")
    builder.button(text="🌍 Часовой пояс",    callback_data="set:timezone")
    builder.button(text="🌐 Язык",            callback_data="menu:language")
    builder.button(text="🔔 Уведомления",     callback_data="menu:notifications")
    # 18+ только для Premium
    is_premium = user.subscription_status == "premium"
    style_val  = user.style.value if hasattr(user.style, "value") else user.style
    if is_premium:
        if style_val == "hard_plus":
            builder.button(text="🔞 18+ режим: ВКЛ ✅", callback_data="toggle_adult:off")
        else:
            builder.button(text="🔞 18+ режим: ВЫКЛ",   callback_data="toggle_adult:on")
    builder.button(text="◀️ Главное меню",    callback_data="back:main")
    builder.adjust(2, 2, 2, 1)
    return builder.as_markup()


def kb_style(is_premium: bool = False):
    builder = InlineKeyboardBuilder()
    for key, label in STYLE_LABELS.items():
        if key == "hard_plus" and not is_premium:
            continue  # скрываем 18+ для free
        builder.button(text=label, callback_data=f"set_style:{key}")
    builder.button(text="◀️ Назад", callback_data="menu:settings")
    builder.adjust(1)
    return builder.as_markup()


def kb_purpose():
    builder = InlineKeyboardBuilder()
    for key, label in PURPOSE_LABELS.items():
        builder.button(text=label, callback_data=f"set_purpose:{key}")
    builder.button(text="◀️ Назад", callback_data="menu:settings")
    builder.adjust(2)
    return builder.as_markup()


def kb_timezone():
    builder = InlineKeyboardBuilder()
    for key, label in TIMEZONE_LABELS.items():
        builder.button(text=label, callback_data=f"set_tz:{key}")
    builder.button(text="◀️ Назад", callback_data="menu:settings")
    builder.adjust(2)
    return builder.as_markup()


# ─── Открыть настройки ────────────────────────────────────────────────────────

@router.message(Command("settings"))
async def cmd_settings(message: Message) -> None:
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = result.scalar_one_or_none()
    if not user:
        await message.answer("Сначала /start")
        return
    await message.answer(_profile_text(user), reply_markup=kb_settings(user), parse_mode="HTML")


@router.callback_query(F.data == "menu:settings")
async def menu_settings(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = result.scalar_one_or_none()
    await callback.message.edit_text(_profile_text(user), reply_markup=kb_settings(user), parse_mode="HTML")
    await callback.answer()


def _profile_text(user: User) -> str:
    style_val = user.style.value if hasattr(user.style, "value") else user.style
    style   = STYLE_LABELS.get(style_val, style_val)
    purpose = PURPOSE_LABELS.get(user.purpose, "—")
    tz      = TIMEZONE_LABELS.get(user.timezone, "—")
    premium = "⭐️ Premium" if user.subscription_status == "premium" else "Free"
    lang    = getattr(user, "language", "ru").upper()
    return (
        f"⚙️ <b>Настройки профиля</b>\n\n"
        f"👤 Имя: <b>{user.name or '—'}</b>\n"
        f"🎭 Стиль: {style}\n"
        f"🎯 Цель: {purpose}\n"
        f"🌍 Часовой пояс: {tz}\n"
        f"🌐 Язык: {lang}\n"
        f"💎 Подписка: {premium}\n"
        f"📊 Discipline score: {user.discipline_score}/100"
    )


# ─── Изменить имя ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "set:name")
async def set_name_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text("✏️ Напиши новое <b>имя</b>:", parse_mode="HTML")
    await state.set_state(SettingsStates.editing_name)
    await callback.answer()


@router.message(SettingsStates.editing_name)
async def set_name_save(message: Message, state: FSMContext) -> None:
    name = message.text.strip()[:50]
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = result.scalar_one_or_none()
        if user:
            user.name = name
            await session.commit()
    await state.clear()
    await message.answer(f"✅ Имя изменено на <b>{name}</b>", reply_markup=kb_main_menu(), parse_mode="HTML")


# ─── Изменить стиль ───────────────────────────────────────────────────────────

@router.callback_query(F.data == "set:style")
async def set_style_menu(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
    is_premium = user.subscription_status == "premium" if user else False
    await callback.message.edit_text("🎭 Выбери <b>стиль общения</b>:",
                                     reply_markup=kb_style(is_premium), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("set_style:"))
async def set_style_save(callback: CallbackQuery) -> None:
    style = callback.data.split(":")[1]
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if user:
            if style == "hard_plus" and user.subscription_status != "premium":
                await callback.answer("⭐️ 18+ режим только для Premium!", show_alert=True); return
            user.style = UserStyle(style)
            await session.commit()
    label = STYLE_LABELS.get(style, style)
    await callback.message.edit_text(f"✅ Стиль изменён: {label}", reply_markup=kb_main_menu())
    await callback.answer()


# ─── Изменить цель ────────────────────────────────────────────────────────────

@router.callback_query(F.data == "set:purpose")
async def set_purpose_menu(callback: CallbackQuery) -> None:
    await callback.message.edit_text("🎯 Выбери <b>основную цель</b>:", reply_markup=kb_purpose(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("set_purpose:"))
async def set_purpose_save(callback: CallbackQuery) -> None:
    purpose = callback.data.split(":")[1]
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = result.scalar_one_or_none()
        if user:
            user.purpose = purpose
            await session.commit()
    label = PURPOSE_LABELS.get(purpose, purpose)
    await callback.message.edit_text(f"✅ Цель изменена: {label}", reply_markup=kb_main_menu())
    await callback.answer()


# ─── Изменить часовой пояс ────────────────────────────────────────────────────

@router.callback_query(F.data == "set:timezone")
async def set_timezone_menu(callback: CallbackQuery) -> None:
    await callback.message.edit_text("🌍 Выбери <b>часовой пояс</b>:", reply_markup=kb_timezone(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("set_tz:"))
async def set_timezone_save(callback: CallbackQuery) -> None:
    tz = callback.data.split(":")[1]
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = result.scalar_one_or_none()
        if user:
            user.timezone = tz
            await session.commit()
    label = TIMEZONE_LABELS.get(tz, tz)
    await callback.message.edit_text(f"✅ Часовой пояс: {label}", reply_markup=kb_main_menu())
    await callback.answer()