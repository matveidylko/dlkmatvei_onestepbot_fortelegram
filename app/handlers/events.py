from datetime import date, timedelta

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from app.database.models import Event, User
from app.database.session import async_session_factory
from app.keyboards.events_kb import kb_event_actions, kb_events_list, kb_quick_date, kb_remind_before, kb_repeat_frequency
from app.keyboards.habits_kb import kb_repeat_days
from app.keyboards.main_menu import kb_main_menu
from app.services.event_service import create_event, delete_event, get_user_events
from app.states.states import EventStates
from app.utils.parsers import parse_date_or_error, parse_time_or_error

router = Router()


@router.callback_query(F.data == "menu:events")
async def show_events(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        events = await get_user_events(session, user.id)
    text = f"📅 <b>События</b> ({len(events)}):" if events else "📅 <b>Событий пока нет</b>"
    await callback.message.edit_text(text, reply_markup=kb_events_list(events), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("view_event:"))
async def view_event(callback: CallbackQuery) -> None:
    event_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        result = await session.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()
    if not event:
        await callback.answer("Событие не найдено")
        return

    date_str   = event.event_date.strftime("%d.%m.%Y") if event.event_date else "Без даты"
    time_str   = event.event_time or "Без времени"
    repeat_str = event.repeat_days or "единоразово"
    remind_str = f"за {event.remind_before} мин" if event.remind_before else "без напоминания"

    await callback.message.edit_text(
        f"📅 <b>{event.action}</b>\n\n"
        f"📆 Дата: {date_str}\n"
        f"🕐 Время: {time_str}\n"
        f"🔁 Повтор: {repeat_str}\n"
        f"⏰ Напомнить: {remind_str}",
        reply_markup=kb_event_actions(event_id),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Добавление события ───────────────────────────────────────────────────────

@router.callback_query(F.data == "add_event")
async def add_event_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text(
        "📅 Напиши <b>название события</b>:\n"
        "<i>Например: Встреча с командой, День рождения мамы</i>",
        parse_mode="HTML"
    )
    await state.set_state(EventStates.entering_action)
    await callback.answer()


@router.message(EventStates.entering_action)
async def event_action(message: Message, state: FSMContext) -> None:
    await state.update_data(action=message.text.strip())
    await message.answer("📅 Когда событие?", reply_markup=kb_quick_date())
    await state.set_state(EventStates.entering_time)


# ─── Быстрый выбор даты ───────────────────────────────────────────────────────

@router.callback_query(EventStates.entering_time, F.data.startswith("event_date:"))
async def event_quick_date(callback: CallbackQuery, state: FSMContext) -> None:
    preset = callback.data.split(":")[1]
    today = date.today()

    if preset == "today":
        event_date = today
    elif preset == "tomorrow":
        event_date = today + timedelta(days=1)
    elif preset == "week":
        event_date = today + timedelta(weeks=1)
    elif preset == "repeat":
        # Повторяющееся — без конкретной даты, идём к выбору дней
        await state.update_data(event_date=None, is_repeat=True)
        await callback.message.edit_text(
            "🔁 Выбери дни повторения:",
            reply_markup=kb_repeat_days([])
        )
        await state.set_state(EventStates.entering_repeat_days)
        await callback.answer()
        return
    else:  # custom
        await callback.message.edit_text(
            "✏️ Введи дату:\n<i>01.03.26 / завтра / через неделю</i>",
            parse_mode="HTML"
        )
        await callback.answer()
        return

    await state.update_data(event_date=event_date.isoformat(), is_repeat=False)
    await callback.message.edit_text(
        "🕐 В какое время?\n<i>9:00 / 9.00 / 900 — или «-» без времени</i>",
        parse_mode="HTML"
    )
    await callback.answer()


@router.message(EventStates.entering_time)
async def event_date_or_time(message: Message, state: FSMContext) -> None:
    data = await state.get_data()

    if "event_date" in data:
        # Уже есть дата — это ввод времени
        event_time, error = parse_time_or_error(message.text.strip())
        if error:
            await message.answer(error, parse_mode="HTML")
            return
        await state.update_data(event_time=event_time)
        await message.answer(
            "🔁 Как часто повторять событие?",
            reply_markup=kb_repeat_frequency()
        )
        await state.set_state(EventStates.entering_repeat_days)
    else:
        # Ввод кастомной даты
        event_date, error = parse_date_or_error(message.text.strip())
        if error:
            await message.answer(error, parse_mode="HTML")
            return
        await state.update_data(event_date=event_date.isoformat(), is_repeat=False)
        await message.answer(
            "🕐 В какое время?\n<i>9:00 / 9.00 / 900 — или «-» без времени</i>",
            parse_mode="HTML"
        )


# ─── Напоминание за N минут ───────────────────────────────────────────────────

@router.callback_query(EventStates.entering_repeat_days, F.data.startswith("event_repeat:"))
async def event_repeat_freq(callback: CallbackQuery, state: FSMContext) -> None:
    freq = callback.data.split(":")[1]
    await state.update_data(repeat_freq=None if freq == "none" else freq)
    await callback.message.edit_text(
        "⏰ За сколько напомнить?",
        reply_markup=kb_remind_before()
    )
    await callback.answer()


@router.callback_query(EventStates.entering_repeat_days, F.data.startswith("remind_before:"))
async def event_remind_before(callback: CallbackQuery, state: FSMContext) -> None:
    minutes = int(callback.data.split(":")[1])
    await state.update_data(remind_before=minutes if minutes > 0 else None)
    await _save_event(callback, state)
    await callback.answer()


# ─── Дни повторения ───────────────────────────────────────────────────────────

@router.callback_query(EventStates.entering_repeat_days, F.data.startswith("day:"))
async def event_toggle_day(callback: CallbackQuery, state: FSMContext) -> None:
    day = callback.data.split(":")[1]
    data = await state.get_data()
    selected = data.get("selected_days", [])
    if day in selected:
        selected.remove(day)
    else:
        selected.append(day)
    await state.update_data(selected_days=selected)
    await callback.message.edit_reply_markup(reply_markup=kb_repeat_days(selected))
    await callback.answer()


@router.callback_query(EventStates.entering_repeat_days, F.data.startswith("days_preset:"))
async def event_preset_days(callback: CallbackQuery, state: FSMContext) -> None:
    from app.keyboards.habits_kb import ALL_DAYS, EVERY_OTHER, WEEKDAYS
    preset = callback.data.split(":")[1]
    selected = {"weekdays": WEEKDAYS, "all": ALL_DAYS, "other": EVERY_OTHER}.get(preset, [])
    await state.update_data(selected_days=list(selected))
    await callback.message.edit_reply_markup(reply_markup=kb_repeat_days(list(selected)))
    await callback.answer()


@router.callback_query(EventStates.entering_repeat_days, F.data == "days_done")
async def event_days_done(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    selected = data.get("selected_days", [])
    await state.update_data(repeat_days=",".join(selected) if selected else None)
    await _save_event(callback, state)
    await callback.answer()


async def _save_event(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    event_date = date.fromisoformat(data["event_date"]) if data.get("event_date") else None

    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        event = await create_event(
            session,
            user_id=user.id,
            action=data["action"],
            event_date=event_date,
            event_time=data.get("event_time"),
            remind_before=data.get("remind_before", 15),
            repeat_days=data.get("repeat_days"),
            repeat_freq=data.get("repeat_freq"),
        )
        from app.scheduler.jobs import register_event_reminder
        register_event_reminder(callback.bot, event, user)

    await state.clear()
    date_str = f" {event_date.strftime('%d.%m.%Y')}" if event_date else ""
    time_str = f" в {event.event_time}" if event.event_time else ""
    await callback.message.edit_text(
        f"✅ Событие <b>«{event.action}»</b>{date_str}{time_str} добавлено!",
        reply_markup=kb_main_menu(),
        parse_mode="HTML"
    )


# ─── Удалить / Назад ─────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("delete_event:"))
async def on_delete_event(callback: CallbackQuery) -> None:
    event_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        await delete_event(session, event_id, user.id)
    await callback.message.edit_text("🗑 Событие удалено.", reply_markup=kb_main_menu())
    await callback.answer()


@router.callback_query(F.data == "back:events")
async def back_to_events(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        events = await get_user_events(session, user.id)
    await callback.message.edit_text(
        "📅 <b>События</b>:", reply_markup=kb_events_list(events), parse_mode="HTML"
    )
    await callback.answer()


async def _get_user(session, telegram_id: int) -> User:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return result.scalar_one_or_none()