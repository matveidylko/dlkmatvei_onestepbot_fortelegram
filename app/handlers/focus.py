"""
focus.py — Фокус-сессия 2.0 с Pomodoro

Режимы:
- Обычный таймер: 15/25/45/60/своё время
- Pomodoro: 25 мин работа → 5 мин перерыв, счётчик помидоров 🍅
- Длинный перерыв после 4 помидоров (15 мин)

Состояния: выбор привычки → выбор режима → таймер → итог
"""
import asyncio
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import FocusSession, Habit, User
from app.database.session import async_session_factory
from app.keyboards.habits_kb import kb_habits_list
from app.keyboards.main_menu import kb_main_menu
from app.states.states import FocusStates

router  = Router()
logger  = logging.getLogger(__name__)

TIMER_OPTIONS   = [15, 25, 45, 60]
POMODORO_WORK   = 25
POMODORO_BREAK  = 5
POMODORO_LONG   = 15   # длинный перерыв после 4 помидоров


# ─── Клавиатуры ──────────────────────────────────────────────────────────────

def kb_mode_select(habit_duration: int = None) -> any:
    b = InlineKeyboardBuilder()
    # Pomodoro
    b.button(text="🍅 Pomodoro 25/5",     callback_data="focus_mode:pomodoro")
    b.button(text="🍅🍅 Pomodoro 4-цикла", callback_data="focus_mode:pomodoro4")
    # Обычные таймеры
    opts = list(TIMER_OPTIONS)
    if habit_duration and habit_duration not in opts:
        opts = [habit_duration] + opts
    for minutes in opts:
        label = f"✨ {minutes} мин" if habit_duration and minutes == habit_duration else f"⏱ {minutes} мин"
        b.button(text=label, callback_data=f"focus_mode:timer:{minutes}")
    b.button(text="✏️ Своё время",  callback_data="focus_mode:custom")
    b.button(text="◀️ Назад",       callback_data="back:main")
    b.adjust(2, 2, 2, 2, 1)
    return b.as_markup()


def kb_focus_active(session_id: int, mode: str = "timer") -> any:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Завершить",   callback_data=f"focus_stop:{session_id}")
    if mode == "pomodoro":
        b.button(text="⏭ Пропустить перерыв", callback_data=f"focus_skip_break:{session_id}")
    else:
        b.button(text="🔄 +25 мин",  callback_data=f"focus_extend:{session_id}")
    b.adjust(2)
    return b.as_markup()


def kb_break_ready(session_id: int) -> any:
    b = InlineKeyboardBuilder()
    b.button(text="▶️ Следующий помидор",  callback_data=f"focus_next_pomodoro:{session_id}")
    b.button(text="✅ Закончить сессию",   callback_data=f"focus_stop:{session_id}")
    b.adjust(1)
    return b.as_markup()


def kb_focus_end() -> any:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Завершить",      callback_data="focus_done")
    b.button(text="🍅 Ещё помидор",   callback_data="focus_more_pomodoro")
    b.button(text="🔄 Обычный режим", callback_data="focus_more_timer")
    b.adjust(1, 2)
    return b.as_markup()


# ─── Точка входа ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "menu:focus")
async def focus_start(callback: CallbackQuery, state: FSMContext) -> None:
    async with async_session_factory() as session:
        user   = await _get_user(session, callback.from_user.id)
        hab_r  = await session.execute(
            select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        )
        habits = list(hab_r.scalars().all())

    if not habits:
        await callback.message.edit_text(
            "⏱ <b>Фокус-сессия</b>\n\nСначала добавь привычку 🔥",
            reply_markup=kb_main_menu(), parse_mode="HTML"
        )
        await callback.answer(); return

    await callback.message.edit_text(
        "⏱ <b>Фокус-сессия</b>\n\nВыбери <b>привычку</b> для фокуса:",
        reply_markup=kb_habits_list(habits), parse_mode="HTML"
    )
    await state.set_state(FocusStates.choosing_habit)
    await callback.answer()


@router.callback_query(F.data.startswith("focus_habit:"))
async def focus_from_habit(callback: CallbackQuery, state: FSMContext) -> None:
    habit_id = int(callback.data.split(":")[1])
    await state.update_data(habit_id=habit_id)
    async with async_session_factory() as session:
        h = await session.execute(select(Habit).where(Habit.id == habit_id))
        habit = h.scalar_one_or_none()
    hdur = habit.duration_minutes if habit else None
    await callback.message.edit_text(
        "⏱ Выбери <b>режим</b> фокус-сессии:",
        reply_markup=kb_mode_select(hdur), parse_mode="HTML"
    )
    await state.set_state(FocusStates.in_progress)
    await callback.answer()


@router.callback_query(FocusStates.choosing_habit, F.data.startswith("view_habit:"))
async def focus_choose_habit(callback: CallbackQuery, state: FSMContext) -> None:
    habit_id = int(callback.data.split(":")[1])
    await state.update_data(habit_id=habit_id)
    async with async_session_factory() as session:
        h = await session.execute(select(Habit).where(Habit.id == habit_id))
        habit = h.scalar_one_or_none()
    hdur = habit.duration_minutes if habit else None
    await callback.message.edit_text(
        "⏱ Выбери <b>режим</b>:",
        reply_markup=kb_mode_select(hdur), parse_mode="HTML"
    )
    await state.set_state(FocusStates.in_progress)
    await callback.answer()


# ─── Выбор режима ─────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("focus_mode:"))
async def focus_mode_selected(callback: CallbackQuery, state: FSMContext) -> None:
    parts  = callback.data.split(":")
    mode   = parts[1]   # "pomodoro" | "pomodoro4" | "timer" | "custom"

    if mode == "custom":
        await callback.message.edit_text(
            "✏️ Введи <b>количество минут</b>:\n<i>Например: 20, 90, 120</i>",
            parse_mode="HTML"
        )
        await state.set_state(FocusStates.entering_custom)
        await callback.answer(); return

    if mode == "timer":
        minutes = int(parts[2])
        await _start_simple_timer(callback, state, minutes)
    elif mode == "pomodoro":
        await _start_pomodoro(callback, state, total_cycles=1)
    elif mode == "pomodoro4":
        await _start_pomodoro(callback, state, total_cycles=4)

    await callback.answer()


@router.message(FocusStates.entering_custom)
async def focus_custom_input(message: Message, state: FSMContext) -> None:
    try:
        minutes = int(message.text.strip())
        if not 1 <= minutes <= 480:
            await message.answer("⚠️ От 1 до 480 минут"); return
    except ValueError:
        await message.answer("⚠️ Введи целое число"); return

    async with async_session_factory() as session:
        user = await _get_user(session, message.from_user.id)
        fs = FocusSession(user_id=user.id, duration_minutes=minutes, completed=False)
        session.add(fs)
        await session.commit()
        await session.refresh(fs)

    await state.update_data(session_id=fs.id, duration=minutes, mode="timer", pomodoros=0)
    await state.set_state(FocusStates.in_progress)
    await message.answer(
        f"🎯 <b>Фокус запущен!</b>\n\n"
        f"⏱ <b>{minutes} мин</b> — никаких отвлечений. Удачи! 💪",
        parse_mode="HTML"
    )
    asyncio.create_task(_notify_end(message.bot, message.from_user.id, minutes, fs.id, state))


# ─── Простой таймер ──────────────────────────────────────────────────────────

async def _start_simple_timer(callback: CallbackQuery, state: FSMContext, minutes: int) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        fs   = FocusSession(user_id=user.id, duration_minutes=minutes, completed=False)
        session.add(fs)
        await session.commit()
        await session.refresh(fs)

    await state.update_data(session_id=fs.id, duration=minutes, mode="timer", pomodoros=0)

    await callback.message.edit_text(
        f"🎯 <b>Фокус запущен!</b>\n\n"
        f"⏱ <b>{minutes} мин</b> — никаких отвлечений.\n"
        f"Уведомлю когда время выйдет 💪",
        reply_markup=kb_focus_active(fs.id, "timer"),
        parse_mode="HTML"
    )
    asyncio.create_task(_notify_end(callback.bot, callback.from_user.id, minutes, fs.id, state))


# ─── Pomodoro ─────────────────────────────────────────────────────────────────

async def _start_pomodoro(callback: CallbackQuery, state: FSMContext, total_cycles: int = 1) -> None:
    cycle = 1
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        fs   = FocusSession(
            user_id=user.id, duration_minutes=POMODORO_WORK * total_cycles,
            completed=False, pomodoro_count=0
        )
        session.add(fs)
        await session.commit()
        await session.refresh(fs)

    await state.update_data(
        session_id=fs.id, mode="pomodoro",
        pomodoros=0, total_cycles=total_cycles, current_cycle=1
    )

    tomatoes = "🍅" * cycle + "⬜" * (total_cycles - cycle)
    await callback.message.edit_text(
        f"🍅 <b>Pomodoro начат!</b>\n\n"
        f"Цикл {cycle}/{total_cycles}  {tomatoes}\n"
        f"⏱ <b>{POMODORO_WORK} мин работы</b>\n\n"
        f"Полная концентрация. Удачи! 💪",
        reply_markup=kb_focus_active(fs.id, "pomodoro"),
        parse_mode="HTML"
    )
    asyncio.create_task(
        _pomodoro_work_tick(callback.bot, callback.from_user.id, fs.id, state, total_cycles, cycle)
    )


async def _pomodoro_work_tick(
    bot, tg_id: int, session_id: int,
    state: FSMContext, total_cycles: int, current_cycle: int
) -> None:
    """Ждёт POMODORO_WORK минут → сообщает о перерыве."""
    await asyncio.sleep(POMODORO_WORK * 60)

    # Обновляем счётчик помидоров в БД
    async with async_session_factory() as session:
        fs_r = await session.execute(select(FocusSession).where(FocusSession.id == session_id))
        fs   = fs_r.scalar_one_or_none()
        if not fs or fs.completed:
            return
        fs.pomodoro_count = (fs.pomodoro_count or 0) + 1
        await session.commit()

    # Длинный или короткий перерыв
    is_long  = (current_cycle % 4 == 0)
    break_m  = POMODORO_LONG if is_long else POMODORO_BREAK
    tomatoes = "🍅" * current_cycle + "⬜" * (total_cycles - current_cycle)

    if current_cycle >= total_cycles:
        # Все циклы завершены
        try:
            await bot.send_message(
                tg_id,
                f"🏆 <b>Все {total_cycles} помидора завершены!</b>\n\n"
                f"{tomatoes}\n\n"
                f"Отличная работа! Как прошла сессия?",
                reply_markup=kb_focus_end(),
                parse_mode="HTML"
            )
        except Exception as e:
            logger.warning(f"Pomodoro final notify failed: {e}")
    else:
        # Перерыв между циклами
        try:
            await bot.send_message(
                tg_id,
                f"☕ <b>Перерыв {'(длинный) ' if is_long else ''}{break_m} мин!</b>\n\n"
                f"{tomatoes}  цикл {current_cycle}/{total_cycles}\n\n"
                f"<i>Встань, разомнись, выпей воды.</i>",
                reply_markup=kb_break_ready(session_id),
                parse_mode="HTML"
            )
        except Exception as e:
            logger.warning(f"Pomodoro break notify failed: {e}")
            return

        # Ждём перерыв и автоматически начинаем следующий
        await asyncio.sleep(break_m * 60)
        # Проверяем — не завершил ли пользователь вручную
        async with async_session_factory() as session:
            fs_r = await session.execute(select(FocusSession).where(FocusSession.id == session_id))
            fs   = fs_r.scalar_one_or_none()
            if not fs or fs.completed:
                return

        next_cycle = current_cycle + 1
        next_tomatoes = "🍅" * next_cycle + "⬜" * (total_cycles - next_cycle)
        try:
            await bot.send_message(
                tg_id,
                f"🍅 <b>Цикл {next_cycle}/{total_cycles}!</b>\n\n"
                f"{next_tomatoes}\n"
                f"⏱ <b>{POMODORO_WORK} мин работы</b>\n\n"
                f"Поехали! 💪",
                reply_markup=kb_focus_active(session_id, "pomodoro"),
                parse_mode="HTML"
            )
        except Exception as e:
            logger.warning(f"Pomodoro next cycle notify failed: {e}")
            return

        asyncio.create_task(
            _pomodoro_work_tick(bot, tg_id, session_id, state, total_cycles, next_cycle)
        )


@router.callback_query(F.data.startswith("focus_next_pomodoro:"))
async def focus_next_pomodoro(callback: CallbackQuery, state: FSMContext) -> None:
    """Пользователь сам нажал «Следующий помидор» не дожидаясь авто."""
    session_id = int(callback.data.split(":")[1])
    data = await state.get_data()
    current = data.get("current_cycle", 1)
    total   = data.get("total_cycles", 1)
    next_c  = min(current + 1, total)
    await state.update_data(current_cycle=next_c)

    tomatoes = "🍅" * next_c + "⬜" * (total - next_c)
    await callback.message.edit_text(
        f"🍅 <b>Цикл {next_c}/{total}!</b>\n\n"
        f"{tomatoes}\n"
        f"⏱ <b>{POMODORO_WORK} мин</b>  Поехали! 💪",
        reply_markup=kb_focus_active(session_id, "pomodoro"),
        parse_mode="HTML"
    )
    asyncio.create_task(
        _pomodoro_work_tick(callback.bot, callback.from_user.id, session_id, state, total, next_c)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("focus_skip_break:"))
async def focus_skip_break(callback: CallbackQuery, state: FSMContext) -> None:
    """Пропустить перерыв и начать следующий помидор сразу."""
    session_id = int(callback.data.split(":")[1])
    data = await state.get_data()
    current = data.get("current_cycle", 1)
    total   = data.get("total_cycles", 1)
    next_c  = min(current + 1, total)
    await state.update_data(current_cycle=next_c)

    tomatoes = "🍅" * next_c + "⬜" * (total - next_c)
    await callback.message.edit_text(
        f"⏭ <b>Перерыв пропущен!</b>\n"
        f"🍅 Цикл {next_c}/{total}  {tomatoes}\n"
        f"⏱ {POMODORO_WORK} мин. Давай! 💪",
        reply_markup=kb_focus_active(session_id, "pomodoro"),
        parse_mode="HTML"
    )
    asyncio.create_task(
        _pomodoro_work_tick(callback.bot, callback.from_user.id, session_id, state, total, next_c)
    )
    await callback.answer()


# ─── Продление / Завершение ──────────────────────────────────────────────────

@router.callback_query(F.data.startswith("focus_extend:"))
async def focus_extend(callback: CallbackQuery, state: FSMContext) -> None:
    """Добавляем ещё 25 минут к текущей сессии."""
    session_id = int(callback.data.split(":")[1])
    data = await state.get_data()
    extra = 25
    await callback.answer(f"✅ +{extra} мин добавлено!")
    await callback.message.edit_text(
        f"⏱ <b>+{extra} мин!</b> Продолжай концентрацию 💪",
        reply_markup=kb_focus_active(session_id, "timer"),
        parse_mode="HTML"
    )
    asyncio.create_task(_notify_end(callback.bot, callback.from_user.id, extra, session_id, state))


@router.callback_query(F.data.startswith("focus_stop:"))
async def focus_stop(callback: CallbackQuery, state: FSMContext) -> None:
    session_id = int(callback.data.split(":")[1])
    data       = await state.get_data()
    duration   = data.get("duration", 0)
    pomodoros  = data.get("pomodoros", 0)
    mode       = data.get("mode", "timer")

    async with async_session_factory() as session:
        fs_r = await session.execute(select(FocusSession).where(FocusSession.id == session_id))
        fs   = fs_r.scalar_one_or_none()
        if fs:
            fs.completed = True
            duration = fs.duration_minutes or duration
            pomodoros = fs.pomodoro_count or pomodoros
            await session.commit()
        await _add_focus_minutes(session, callback.from_user.id, duration)

        # Достижение за фокус
        from app.services.achievements import check_and_award, format_achievement
        user_r  = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user    = user_r.scalar_one_or_none()
        new_ach = await check_and_award(session, user, "focus_done") if user else []

    await state.clear()

    # Аналитика сессии
    pomo_line = f"\n🍅 Помидоров: <b>{pomodoros}</b>" if pomodoros > 0 else ""

    # Общий фокус за всё время
    focus_total = 0
    async with async_session_factory() as _s:
        from sqlalchemy import func as _func
        from app.database.models import FocusSession as _FS, User as _U
        u_r = await _s.execute(select(_U).where(_U.telegram_id == callback.from_user.id))
        u   = u_r.scalar_one_or_none()
        if u:
            tot_r = await _s.execute(
                select(_func.sum(_FS.duration_minutes)).where(
                    _FS.user_id == u.id, _FS.completed == True
                )
            )
            focus_total = tot_r.scalar() or 0

    # Контекстная реакция на продолжительность
    if duration >= 90:
        reaction = "🔥 Мощная сессия!"
    elif duration >= 45:
        reaction = "💪 Отличная работа!"
    elif duration >= 25:
        reaction = "✅ Хорошая сессия!"
    else:
        reaction = "🌱 Маленький шаг в правильном направлении."

    total_hours = focus_total // 60
    total_line = f"\n📊 Всего в фокусе: <b>{total_hours}ч {focus_total%60}мин</b>" if focus_total > 0 else ""

    await callback.message.edit_text(
        f"✅ <b>Сессия завершена!</b>\n\n"
        f"⏱ Время: <b>{duration} мин</b>{pomo_line}{total_line}\n\n"
        f"{reaction}",
        reply_markup=kb_main_menu(),
        parse_mode="HTML"
    )
    await callback.answer()

    for code in new_ach:
        if code != "__premium_granted__":
            await callback.message.answer(
                f"🎉 <b>Достижение!</b>\n{format_achievement(code)}", parse_mode="HTML"
            )


@router.callback_query(F.data == "focus_done")
async def focus_done_final(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await focus_stop.__wrapped__(callback, state) if hasattr(focus_stop, '__wrapped__') else None
    # Fallback
    sid = data.get("session_id")
    if sid:
        await focus_stop.callback(callback, state) if hasattr(focus_stop, 'callback') else None
    await callback.answer()
    await state.clear()
    await callback.message.edit_text("✅ Сессия завершена!", reply_markup=kb_main_menu())


@router.callback_query(F.data == "focus_more_pomodoro")
async def focus_more_pomodoro(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(pomodoros=0, current_cycle=1, total_cycles=1)
    await _start_pomodoro(callback, state, total_cycles=1)
    await callback.answer()


@router.callback_query(F.data == "focus_more_timer")
async def focus_more_timer(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text(
        "⏱ Выбери режим:", reply_markup=kb_mode_select(), parse_mode="HTML"
    )
    await state.set_state(FocusStates.in_progress)
    await callback.answer()


# ─── Уведомление об окончании обычного таймера ────────────────────────────────

async def _notify_end(bot, tg_id: int, minutes: int, session_id: int, state: FSMContext) -> None:
    await asyncio.sleep(minutes * 60)
    async with async_session_factory() as session:
        fs_r = await session.execute(select(FocusSession).where(FocusSession.id == session_id))
        fs   = fs_r.scalar_one_or_none()
        if fs and fs.completed:
            return  # уже завершён вручную
    try:
        await bot.send_message(
            tg_id,
            f"⏰ <b>{minutes} минут истекло!</b>\n\nКак прошла сессия?",
            reply_markup=kb_focus_end(),
            parse_mode="HTML"
        )
    except Exception as e:
        logger.warning(f"Focus notify failed: {e}")


# ─── Хелперы ──────────────────────────────────────────────────────────────────

async def _get_user(session, tg_id: int) -> User:
    r = await session.execute(select(User).where(User.telegram_id == tg_id))
    return r.scalar_one_or_none()


async def _add_focus_minutes(session, tg_id: int, minutes: int) -> None:
    from app.services.stats_service import record_focus
    user = await _get_user(session, tg_id)
    if user:
        await record_focus(session, user.id, minutes)