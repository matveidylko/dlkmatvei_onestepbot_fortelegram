"""
notifications.py — Настройки уведомлений

Позволяет пользователю управлять:
- Итог дня (20:00)
- Утренний брифинг (время — настраиваемое)
- Итоги недели (вс 19:00)
- Умные пуши при пропуске привычек
- Предупреждения о дедлайнах задач/целей
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()


class NotifyStates(StatesGroup):
    entering_morning_time = State()


# ─── Клавиатура ───────────────────────────────────────────────────────────────

def kb_notifications(user: User) -> any:
    def tog(flag: bool) -> str:
        return "✅" if flag else "☐"

    morning_time = user.custom_morning_time or "08:00"

    b = InlineKeyboardBuilder()
    b.button(
        text=f"{tog(user.notify_morning)} ☀️ Утренний брифинг  ({morning_time})",
        callback_data="notify:toggle:morning"
    )
    b.button(
        text="🕐 Изменить время брифинга",
        callback_data="notify:set_morning_time"
    )
    b.button(
        text=f"{tog(user.notify_daily_report)} 📊 Итог дня (20:00)",
        callback_data="notify:toggle:daily_report"
    )
    b.button(
        text=f"{tog(user.notify_weekly)} 📆 Итог недели (вс 19:00)",
        callback_data="notify:toggle:weekly"
    )
    b.button(
        text=f"{tog(user.notify_smart_push)} 🧠 Умные пуши (пропуск привычки)",
        callback_data="notify:toggle:smart_push"
    )
    b.button(
        text=f"{tog(user.notify_deadline_warn)} 🚨 Предупреждения о дедлайнах",
        callback_data="notify:toggle:deadline_warn"
    )
    b.button(text="🔕 Отключить всё",  callback_data="notify:disable_all")
    b.button(text="🔔 Включить всё",   callback_data="notify:enable_all")
    b.button(text="◀️ Назад",          callback_data="back:main")
    b.adjust(1, 1, 1, 1, 1, 1, 2, 1)
    return b.as_markup()


# ─── Точка входа ─────────────────────────────────────────────────────────────

@router.message(Command("notifications"))
async def cmd_notifications(message: Message) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
    if not user:
        await message.answer("Сначала /start"); return
    await message.answer(
        _notify_text(user), reply_markup=kb_notifications(user), parse_mode="HTML"
    )


@router.callback_query(F.data == "menu:notifications")
async def menu_notifications(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
    if not user:
        await callback.answer(); return
    await callback.message.edit_text(
        _notify_text(user), reply_markup=kb_notifications(user), parse_mode="HTML"
    )
    await callback.answer()


# ─── Тоггл настроек ──────────────────────────────────────────────────────────

TOGGLE_FIELDS = {
    "morning":       "notify_morning",
    "daily_report":  "notify_daily_report",
    "weekly":        "notify_weekly",
    "smart_push":    "notify_smart_push",
    "deadline_warn": "notify_deadline_warn",
}

@router.callback_query(F.data.startswith("notify:toggle:"))
async def notify_toggle(callback: CallbackQuery) -> None:
    key = callback.data.split(":")[2]
    field = TOGGLE_FIELDS.get(key)
    if not field:
        await callback.answer(); return

    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        current = getattr(user, field, True)
        setattr(user, field, not current)
        await session.commit()

        await callback.message.edit_text(
            _notify_text(user), reply_markup=kb_notifications(user), parse_mode="HTML"
        )
    status = "включено ✅" if not current else "выключено ☐"
    await callback.answer(f"Уведомление {status}")


@router.callback_query(F.data == "notify:disable_all")
async def notify_disable_all(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        for f in TOGGLE_FIELDS.values():
            setattr(user, f, False)
        await session.commit()
        await callback.message.edit_text(
            _notify_text(user), reply_markup=kb_notifications(user), parse_mode="HTML"
        )
    await callback.answer("🔕 Все уведомления отключены")


@router.callback_query(F.data == "notify:enable_all")
async def notify_enable_all(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        for f in TOGGLE_FIELDS.values():
            setattr(user, f, True)
        await session.commit()
        await callback.message.edit_text(
            _notify_text(user), reply_markup=kb_notifications(user), parse_mode="HTML"
        )
    await callback.answer("🔔 Все уведомления включены")


# ─── Изменить время брифинга ──────────────────────────────────────────────────

@router.callback_query(F.data == "notify:set_morning_time")
async def notify_set_morning_time(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text(
        "🕐 <b>В какое время присылать утренний брифинг?</b>\n\n"
        "Напиши время в формате ЧЧ:ММ\n"
        "<i>07:00  /  08:30  /  09:00</i>",
        parse_mode="HTML"
    )
    await state.set_state(NotifyStates.entering_morning_time)
    await callback.answer()


@router.message(NotifyStates.entering_morning_time)
async def notify_morning_time_input(message: Message, state: FSMContext) -> None:
    from app.utils.parsers import parse_time_or_error
    time_str, error = parse_time_or_error(message.text.strip())
    if error:
        await message.answer(f"❌ {error}\n\nПопробуй ещё раз: <i>08:00</i>", parse_mode="HTML")
        return

    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
        if user:
            user.custom_morning_time = time_str

            # Перерегистрируем брифинг-джоб с новым временем
            from app.scheduler.jobs import get_scheduler, _morning_briefing_user
            from aiogram import Bot
            s = get_scheduler()
            hour, minute = map(int, time_str.split(":"))
            bot = message.bot
            s.add_job(
                _morning_briefing_user,
                trigger="cron",
                hour=hour, minute=minute,
                id=f"morning_briefing_{user.id}",
                replace_existing=True,
                args=[bot, user.id],
            )
            await session.commit()

    await state.clear()
    await message.answer(
        f"✅ Брифинг теперь в <b>{time_str}</b>",
        reply_markup=kb_main_menu(), parse_mode="HTML"
    )


# ─── Вспомогательные ─────────────────────────────────────────────────────────

def _notify_text(user: User) -> str:
    def s(flag: bool) -> str:
        return "✅ вкл" if flag else "☐ выкл"

    morning_time = user.custom_morning_time or "08:00"
    return (
        "🔔 <b>Настройки уведомлений</b>\n\n"
        f"☀️ Утренний брифинг ({morning_time}): {s(user.notify_morning)}\n"
        f"📊 Итог дня (20:00): {s(user.notify_daily_report)}\n"
        f"📆 Итог недели (вс): {s(user.notify_weekly)}\n"
        f"🧠 Умные пуши: {s(user.notify_smart_push)}\n"
        f"🚨 Дедлайны: {s(user.notify_deadline_warn)}\n\n"
        "<i>Все уведомления учитывают твой часовой пояс</i>"
    )