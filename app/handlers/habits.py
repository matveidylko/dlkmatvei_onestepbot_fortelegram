from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.database.models import User
from app.database.session import async_session_factory
from app.keyboards.habits_kb import kb_habit_actions, kb_habits_list, kb_repeat_days
from app.keyboards.main_menu import kb_main_menu
from app.services.habit_service import (
    create_habit, delete_habit, get_user_habits, mark_habit_done
)
from app.states.states import HabitStates
from sqlalchemy import select
from app.utils.safe_parse import cb_int

router = Router()


# ─── Список привычек ──────────────────────────────────────────────────────────

@router.callback_query(F.data == "menu:habits")
async def show_habits(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user_result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = user_result.scalar_one_or_none()
        if not user:
            await callback.answer("Сначала /start", show_alert=True); return
        habits = await get_user_habits(session, user.id)

    if habits:
        total_streak = sum(h.streak_current for h in habits if h.streak_current)
        text = f"🔥 <b>Привычки</b> ({len(habits)})   Суммарный стрик: {total_streak} 🔥"
    else:
        text = "🔥 <b>Привычек пока нет</b>\n\nДобавь первую — маленький шаг меняет всё! 🌱"
    await callback.message.edit_text(text, reply_markup=kb_habits_list(habits), parse_mode="HTML")
    await callback.answer()


# ─── Просмотр привычки ────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("view_habit:"))
async def view_habit(callback: CallbackQuery) -> None:
    from app.database.models import Habit
    habit_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        result = await session.execute(select(Habit).where(Habit.id == habit_id))
        habit = result.scalar_one_or_none()

    if not habit:
        await callback.answer("Привычка не найдена")
        return

    days_str = habit.repeat_days or "каждый день"
    time_str = habit.remind_at or "—"
    dur_str = f"{habit.duration_minutes} мин" if habit.duration_minutes else "—"

    # Визуальный прогресс стрика
    streak = habit.streak_current or 0
    total  = habit.streak_total  or 0
    skip   = habit.skip_count    or 0

    # Огонь-индикатор стрика
    if streak >= 30:
        fire = "🔥🔥🔥"
        fire_msg = "Легенда! 30+ дней подряд"
    elif streak >= 14:
        fire = "🔥🔥"
        fire_msg = "На огне! 2 недели+"
    elif streak >= 7:
        fire = "🔥"
        fire_msg = "Неделя без пропусков!"
    elif streak >= 3:
        fire = "✨"
        fire_msg = "Набираешь темп"
    elif streak > 0:
        fire = "🌱"
        fire_msg = "Только начинаешь"
    else:
        fire = "💤"
        fire_msg = "Пора возобновить"

    # Мини-бар выполнения (из последних 7 значений — приближение)
    consistency = round(total / max(total + skip, 1) * 100) if (total + skip) > 0 else 0
    bar_filled  = round(consistency / 10)
    bar = "█" * bar_filled + "░" * (10 - bar_filled)

    # Теги
    tags_str = ""
    if habit.tags:
        tags_list = [t.strip() for t in habit.tags.split(",") if t.strip()]
        tags_str = "\n🏷 " + "  ".join(tags_list)

    # Карточка — только непустые поля
    meta = []
    if time_str != "—": meta.append(f"⏰ {time_str}")
    if dur_str  != "—": meta.append(f"⏱ {dur_str}")
    meta.append(f"📅 {days_str}")
    meta_line = "  ·  ".join(meta)

    text = (
        f"{fire} <b>{habit.action}</b>\n"
        f"<i>{fire_msg}</i>\n\n"
        f"🔥 <b>{streak}</b> дней  ·  {consistency}% стабильность\n"
        f"<code>{bar}</code>\n"
        f"<i>{total} выполнений  ·  {skip} пропусков</i>\n\n"
        f"{meta_line}"
        f"{tags_str}"
    )
    # Заморозка доступна?
    from datetime import date as _d
    current_week = _d.today().isocalendar()[1]
    freeze_used  = (habit.freeze_last_week == current_week)

    await callback.message.edit_text(
        text,
        reply_markup=kb_habit_actions(habit_id, streak=streak, freeze_used=freeze_used, skip_count=habit.skip_count or 0),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Добавление привычки ──────────────────────────────────────────────────────

@router.callback_query(F.data == "add_habit")
async def add_habit_start(callback: CallbackQuery, state: FSMContext) -> None:
    from app.middlewares.premium import can_add_habit, kb_upgrade
    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = user_r.scalar_one_or_none()
        if user:
            ok, msg = await can_add_habit(session, user)
            if not ok:
                await callback.message.edit_text(msg, reply_markup=kb_upgrade(), parse_mode="HTML")
                await callback.answer()
                return
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    b = InlineKeyboardBuilder()
    b.button(text="❌ Отмена", callback_data="back:habits")
    await callback.message.edit_text(
        "🔥 <b>Новая привычка</b>\n\n"
        "Как называется?\n"
        "<i>Медитация · Пробежка · Читать · Стакан воды</i>",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(HabitStates.entering_action)
    await callback.answer()


@router.message(HabitStates.entering_action)
async def habit_action(message: Message, state: FSMContext) -> None:
    await state.update_data(action=message.text)
    await message.answer(
        "⏰ Время напоминания?\n"
        "<i>07:30 · 21:00 — или «-» без напоминания</i>",
        parse_mode="HTML"
    )
    await state.set_state(HabitStates.entering_time)


@router.message(HabitStates.entering_time)
async def habit_time(message: Message, state: FSMContext) -> None:
    from app.utils.parsers import parse_time_or_error
    remind_at, error = parse_time_or_error(message.text.strip())
    if error:
        await message.answer(error, parse_mode="HTML")
        return
    await state.update_data(remind_at=remind_at)
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    bd = InlineKeyboardBuilder()
    for m in [10, 20, 30, 45, 60]:
        bd.button(text=f"{m} мин", callback_data=f"habit_dur:{m}")
    bd.button(text="—", callback_data="habit_dur:skip")
    bd.adjust(5, 1)
    await message.answer(
        "⏱ Длительность?",
        reply_markup=bd.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(HabitStates.entering_duration)


@router.callback_query(HabitStates.entering_duration, F.data.startswith("habit_dur:"))
async def habit_duration_btn(callback: CallbackQuery, state: FSMContext) -> None:
    val = callback.data.split(":")[1]
    duration = None if val == "skip" else int(val)
    await state.update_data(duration=duration, selected_days=[])
    await callback.message.edit_text(
        "📅 Дни повторения:",
        reply_markup=kb_repeat_days([]),
        parse_mode="HTML"
    )
    await state.set_state(HabitStates.entering_repeat_days)
    await callback.answer()


@router.message(HabitStates.entering_duration)
async def habit_duration(message: Message, state: FSMContext) -> None:
    text = message.text.strip()
    if text == "-":
        duration = None
    elif text.isdigit():
        duration = int(text)
    else:
        await message.answer("Введи число минут или «-»")
        return
    await state.update_data(duration=duration, selected_days=[])
    await message.answer("📅 Дни повторения:", reply_markup=kb_repeat_days([]))
    await state.set_state(HabitStates.entering_repeat_days)


@router.callback_query(HabitStates.entering_repeat_days, F.data.startswith("day:"))
async def habit_toggle_day(callback: CallbackQuery, state: FSMContext) -> None:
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


@router.callback_query(HabitStates.entering_repeat_days, F.data.startswith("days_preset:"))
async def habit_preset_days(callback: CallbackQuery, state: FSMContext) -> None:
    from app.keyboards.habits_kb import ALL_DAYS, EVERY_OTHER, WEEKDAYS
    preset = callback.data.split(":")[1]
    if preset == "weekdays":
        selected = WEEKDAYS.copy()
    elif preset == "all":
        selected = ALL_DAYS.copy()
    else:
        selected = EVERY_OTHER.copy()
    await state.update_data(selected_days=selected)
    await callback.message.edit_reply_markup(reply_markup=kb_repeat_days(selected))
    await callback.answer()


@router.callback_query(HabitStates.entering_repeat_days, F.data == "days_done")
async def habit_days_done(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    selected = data.get("selected_days", [])
    repeat_days = ",".join(selected) if selected else None

    async with async_session_factory() as session:
        user_result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = user_result.scalar_one_or_none()
        habit = await create_habit(
            session,
            user_id=user.id,
            action=data["action"],
            remind_at=data.get("remind_at"),
            duration_minutes=data.get("duration"),
            repeat_days=repeat_days,
        )

        # Регистрируем напоминание в scheduler
        from app.scheduler.jobs import register_habit_reminder
        register_habit_reminder(callback.bot, habit, user)

        # AI подсказка
        from app.config import settings
        from app.services.ai_tips import get_habit_tip
        tip = await get_habit_tip(user, habit.action, settings.GROQ_API_KEY)

    await state.clear()
    text = f"✅ Привычка <b>«{habit.action}»</b> добавлена!\n🔥 Начни сегодня и не прерывай серию!"
    if tip:
        text += f"\n\n💡 <i>{tip}</i>"
    await callback.message.edit_text(text, reply_markup=kb_main_menu(), parse_mode="HTML")
    await callback.answer()


# ─── Выполнено ────────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("done_habit:"))
async def on_done_habit(callback: CallbackQuery) -> None:
    from app.services.achievements import check_and_award, format_achievement
    habit_id = cb_int(callback.data, 1)
    new_achievements = []
    async with async_session_factory() as session:
        user_result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = user_result.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        habit = await mark_habit_done(session, habit_id, user.id)
        if habit and user:
            from app.services.stats_service import record_habit_done
            await record_habit_done(session, user.id)
            new_achievements = await check_and_award(
                session, user, "habit_done", {"streak": habit.streak_current}
            )
            # XP за привычку
            from app.services.gamification import award_habit_xp, update_season_progress
            _xp, _lvl_up, _lg_up = await award_habit_xp(session, user, habit.streak_current or 0)
            await update_season_progress(session, user, "streak", 0)

    if habit:
        streak_msg = f"🔥 Серия: {habit.streak_current} дней!" if habit.streak_current > 1 else "🔥 Отличное начало!"
        await callback.message.edit_text(
            f"✅ <b>{habit.action}</b> выполнено!\n{streak_msg}",
            reply_markup=kb_main_menu(),
            parse_mode="HTML"
        )
        # Подсказка при первом выполнении
        if habit.streak_current == 1:
            from app.services.onboarding_tips import get_tip
            tip = get_tip("first_done")
            if tip:
                await callback.message.answer(tip, parse_mode="HTML")
        # Подсказка при стрике 7
        elif habit.streak_current == 7:
            from app.services.onboarding_tips import get_tip
            tip = get_tip("streak_7")
            if tip:
                await callback.message.answer(tip, parse_mode="HTML")
    await callback.answer("✅ Записано!")

    for code in new_achievements:
        if code == "__premium_granted__":
            await callback.message.answer(
                "⭐️ <b>За достижение тебе выдан Premium на 7 дней!</b>\n\nВсе Premium-функции уже доступны 🎊",
                parse_mode="HTML"
            )
            continue
        await callback.message.answer(
            f"🎉 <b>Новое достижение!</b>\n{format_achievement(code)}",
            parse_mode="HTML"
        )



# ─── Streak Freeze ────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("freeze_habit:"))
async def on_freeze_habit(callback: CallbackQuery) -> None:
    """Заморозить стрик на сегодня — серия не сломается."""
    from app.database.models import Habit, HabitLog
    from datetime import date as date_type
    import datetime

    habit_id = cb_int(callback.data, 1)

    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user   = user_r.scalar_one_or_none()
        if not user:
            await callback.answer(); return

        habit_r = await session.execute(select(Habit).where(Habit.id == habit_id, Habit.user_id == user.id))
        habit   = habit_r.scalar_one_or_none()
        if not habit:
            await callback.answer("Привычка не найдена", show_alert=True); return

        today   = date_type.today()

        # Проверяем — уже выполнена?
        log_r = await session.execute(
            select(HabitLog).where(HabitLog.habit_id == habit_id, HabitLog.date == today, HabitLog.completed == True)
        )
        if log_r.scalar_one_or_none():
            await callback.answer("✅ Уже выполнено сегодня!", show_alert=True); return

        # Лимит: 1 заморозка в неделю (номер недели по ISO)
        current_week = today.isocalendar()[1]
        if habit.freeze_last_week == current_week:
            await callback.answer("❄️ Заморозка уже использована на этой неделе", show_alert=True); return

        if habit.streak_current == 0:
            await callback.answer("Серия и так равна нулю — нечего замораживать", show_alert=True); return

        # Применяем заморозку — добавляем HabitLog как "заморожено" (completed=False, но стрик не обнуляем)
        log = HabitLog(habit_id=habit_id, date=today, completed=False)
        session.add(log)
        habit.freeze_last_week = current_week
        habit.freeze_count     = (habit.freeze_count or 0) + 1
        await session.commit()
        
        # Достижения заморозки
        from app.services.achievements import check_and_award, format_achievement
        new_ach = await check_and_award(
            session, user, "freeze_used", {"freeze_total": habit.freeze_count or 0}
        )

    streak = habit.streak_current
    for code in (new_ach if 'new_ach' in dir() else []):
        if code != "__premium_granted__":
            await callback.message.answer(f"🎉 <b>Новое достижение!</b>\n{format_achievement(code)}", parse_mode="HTML")
    await callback.message.edit_text(
        f"❄️ <b>Серия заморожена!</b>\n\n"
        f"🔥 <b>{habit.action}</b>\n"
        f"Стрик {streak} дней сохранён.\n\n"
        f"<i>Заморозка использована на эту неделю (1/1)</i>",
        reply_markup=kb_main_menu(),
        parse_mode="HTML"
    )
    await callback.answer("❄️ Заморожено!")


# ─── Удалить ──────────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("delete_habit:"))
async def on_delete_habit(callback: CallbackQuery) -> None:
    habit_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        user_result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = user_result.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        await delete_habit(session, habit_id, user.id)

    await callback.message.edit_text("🗑 Привычка удалена.", reply_markup=kb_main_menu())
    await callback.answer()


# ─── Назад ────────────────────────────────────────────────────────────────────