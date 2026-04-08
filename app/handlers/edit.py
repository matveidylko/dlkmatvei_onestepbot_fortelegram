"""
edit.py — Редактирование привычек, целей, задач
"""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import Goal, Habit, Task, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.utils.parsers import parse_date_or_error, parse_time_or_error

router = Router()


class EditStates(StatesGroup):
    # Привычка
    habit_action   = State()
    habit_time     = State()
    # Цель
    goal_title     = State()
    goal_deadline  = State()
    # Задача
    task_action    = State()
    task_date      = State()
    task_priority  = State()


PRIORITY_LABELS = {1: "🔴 Высокий", 2: "🟡 Средний", 3: "🟢 Низкий"}


def kb_edit_habit(habit_id: int):
    builder = InlineKeyboardBuilder()
    builder.button(text="✏️ Название",    callback_data=f"edit_habit_action:{habit_id}")
    builder.button(text="⏰ Время",       callback_data=f"edit_habit_time:{habit_id}")
    builder.button(text="◀️ Назад",       callback_data=f"view_habit:{habit_id}")
    builder.adjust(2, 1)
    return builder.as_markup()


def kb_edit_goal(goal_id: int):
    builder = InlineKeyboardBuilder()
    builder.button(text="✏️ Название",    callback_data=f"edit_goal_title:{goal_id}")
    builder.button(text="📅 Дедлайн",    callback_data=f"edit_goal_deadline:{goal_id}")
    builder.button(text="◀️ Назад",       callback_data=f"view_goal:{goal_id}")
    builder.adjust(2, 1)
    return builder.as_markup()


def kb_edit_task(task_id: int):
    builder = InlineKeyboardBuilder()
    builder.button(text="✏️ Название",    callback_data=f"edit_task_action:{task_id}")
    builder.button(text="📅 Дата",        callback_data=f"edit_task_date:{task_id}")
    builder.button(text="🚦 Приоритет",   callback_data=f"edit_task_priority:{task_id}")
    builder.button(text="◀️ Назад",       callback_data=f"view_task:{task_id}")
    builder.adjust(2, 1, 1)
    return builder.as_markup()


def kb_priority(task_id: int):
    builder = InlineKeyboardBuilder()
    for p, label in PRIORITY_LABELS.items():
        builder.button(text=label, callback_data=f"set_priority:{task_id}:{p}")
    builder.button(text="◀️ Назад", callback_data=f"edit_task:{task_id}")
    builder.adjust(1)
    return builder.as_markup()


# ─── Открыть редактор ─────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("edit_habit:"))
async def edit_habit_menu(callback: CallbackQuery) -> None:
    habit_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        result = await session.execute(select(Habit).where(Habit.id == habit_id))
        habit = result.scalar_one_or_none()
    if not habit:
        await callback.answer("Не найдено")
        return
    await callback.message.edit_text(
        f"✏️ <b>Редактирование привычки</b>\n\n"
        f"Название: {habit.action}\n"
        f"Время: {habit.remind_at or '—'}",
        reply_markup=kb_edit_habit(habit_id),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("edit_goal:"))
async def edit_goal_menu(callback: CallbackQuery) -> None:
    goal_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        result = await session.execute(select(Goal).where(Goal.id == goal_id))
        goal = result.scalar_one_or_none()
    if not goal:
        await callback.answer("Не найдено")
        return
    deadline = goal.deadline.strftime("%d.%m.%Y") if goal.deadline else "—"
    await callback.message.edit_text(
        f"✏️ <b>Редактирование цели</b>\n\n"
        f"Название: {goal.title}\n"
        f"Дедлайн: {deadline}",
        reply_markup=kb_edit_goal(goal_id),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("edit_task:"))
async def edit_task_menu(callback: CallbackQuery) -> None:
    task_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        result = await session.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one_or_none()
    if not task:
        await callback.answer("Не найдено")
        return
    priority = PRIORITY_LABELS.get(task.priority, "—")
    date_str = task.due_date.strftime("%d.%m.%Y") if task.due_date else "—"
    await callback.message.edit_text(
        f"✏️ <b>Редактирование задачи</b>\n\n"
        f"Название: {task.action}\n"
        f"Дата: {date_str}\n"
        f"Приоритет: {priority}",
        reply_markup=kb_edit_task(task_id),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Редактирование привычки ──────────────────────────────────────────────────

@router.callback_query(F.data.startswith("edit_habit_action:"))
async def edit_habit_action_start(callback: CallbackQuery, state: FSMContext) -> None:
    habit_id = int(callback.data.split(":")[1])
    await state.update_data(edit_id=habit_id)
    await callback.message.edit_text("✏️ Введи новое <b>название привычки</b>:", parse_mode="HTML")
    await state.set_state(EditStates.habit_action)
    await callback.answer()


@router.message(EditStates.habit_action)
async def edit_habit_action_save(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    habit_id = data["edit_id"]
    async with async_session_factory() as session:
        result = await session.execute(select(Habit).where(Habit.id == habit_id))
        habit = result.scalar_one_or_none()
        if habit:
            habit.action = message.text.strip()
            await session.commit()
    await state.clear()
    await message.answer("✅ Название привычки обновлено!", reply_markup=kb_main_menu())


@router.callback_query(F.data.startswith("edit_habit_time:"))
async def edit_habit_time_start(callback: CallbackQuery, state: FSMContext) -> None:
    habit_id = int(callback.data.split(":")[1])
    await state.update_data(edit_id=habit_id)
    await callback.message.edit_text(
        "⏰ Введи новое <b>время напоминания</b>:\n<i>9:00 / 9.00 / 900 / «-» убрать</i>",
        parse_mode="HTML"
    )
    await state.set_state(EditStates.habit_time)
    await callback.answer()


@router.message(EditStates.habit_time)
async def edit_habit_time_save(message: Message, state: FSMContext) -> None:
    remind_at, error = parse_time_or_error(message.text.strip())
    if error:
        await message.answer(error, parse_mode="HTML")
        return
    data = await state.get_data()
    habit_id = data["edit_id"]
    async with async_session_factory() as session:
        result = await session.execute(select(Habit).where(Habit.id == habit_id))
        habit = result.scalar_one_or_none()
        if habit:
            habit.remind_at = remind_at
            await session.commit()
            # Обновляем джоб в scheduler
            user_result = await session.execute(select(User).where(User.id == habit.user_id))
            user = user_result.scalar_one_or_none()
            if user:
                from app.scheduler.jobs import register_habit_reminder, remove_job
                remove_job(f"habit_reminder_{habit_id}")
                register_habit_reminder(message.bot, habit, user)
    await state.clear()
    await message.answer("✅ Время напоминания обновлено!", reply_markup=kb_main_menu())


# ─── Редактирование цели ──────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("edit_goal_title:"))
async def edit_goal_title_start(callback: CallbackQuery, state: FSMContext) -> None:
    goal_id = int(callback.data.split(":")[1])
    await state.update_data(edit_id=goal_id)
    await callback.message.edit_text("✏️ Введи новое <b>название цели</b>:", parse_mode="HTML")
    await state.set_state(EditStates.goal_title)
    await callback.answer()


@router.message(EditStates.goal_title)
async def edit_goal_title_save(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    async with async_session_factory() as session:
        result = await session.execute(select(Goal).where(Goal.id == data["edit_id"]))
        goal = result.scalar_one_or_none()
        if goal:
            goal.title = message.text.strip()
            await session.commit()
    await state.clear()
    await message.answer("✅ Название цели обновлено!", reply_markup=kb_main_menu())


@router.callback_query(F.data.startswith("edit_goal_deadline:"))
async def edit_goal_deadline_start(callback: CallbackQuery, state: FSMContext) -> None:
    goal_id = int(callback.data.split(":")[1])
    await state.update_data(edit_id=goal_id)
    await callback.message.edit_text(
        "📅 Введи новый <b>дедлайн</b>:\n<i>01.03.26 / завтра / через месяц</i>",
        parse_mode="HTML"
    )
    await state.set_state(EditStates.goal_deadline)
    await callback.answer()


@router.message(EditStates.goal_deadline)
async def edit_goal_deadline_save(message: Message, state: FSMContext) -> None:
    deadline, error = parse_date_or_error(message.text.strip())
    if error:
        await message.answer(error, parse_mode="HTML")
        return
    data = await state.get_data()
    async with async_session_factory() as session:
        result = await session.execute(select(Goal).where(Goal.id == data["edit_id"]))
        goal = result.scalar_one_or_none()
        if goal:
            goal.deadline = deadline
            await session.commit()
    await state.clear()
    await message.answer(
        f"✅ Дедлайн обновлён: {deadline.strftime('%d.%m.%Y')}",
        reply_markup=kb_main_menu()
    )


# ─── Редактирование задачи ────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("edit_task_action:"))
async def edit_task_action_start(callback: CallbackQuery, state: FSMContext) -> None:
    task_id = int(callback.data.split(":")[1])
    await state.update_data(edit_id=task_id)
    await callback.message.edit_text("✏️ Введи новое <b>название задачи</b>:", parse_mode="HTML")
    await state.set_state(EditStates.task_action)
    await callback.answer()


@router.message(EditStates.task_action)
async def edit_task_action_save(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    async with async_session_factory() as session:
        result = await session.execute(select(Task).where(Task.id == data["edit_id"]))
        task = result.scalar_one_or_none()
        if task:
            task.action = message.text.strip()
            await session.commit()
    await state.clear()
    await message.answer("✅ Задача обновлена!", reply_markup=kb_main_menu())


@router.callback_query(F.data.startswith("edit_task_date:"))
async def edit_task_date_start(callback: CallbackQuery, state: FSMContext) -> None:
    task_id = int(callback.data.split(":")[1])
    await state.update_data(edit_id=task_id)
    await callback.message.edit_text(
        "📅 Введи новую <b>дату</b>:\n<i>01.03.26 / завтра / через неделю</i>",
        parse_mode="HTML"
    )
    await state.set_state(EditStates.task_date)
    await callback.answer()


@router.message(EditStates.task_date)
async def edit_task_date_save(message: Message, state: FSMContext) -> None:
    due_date, error = parse_date_or_error(message.text.strip())
    if error:
        await message.answer(error, parse_mode="HTML")
        return
    data = await state.get_data()
    async with async_session_factory() as session:
        result = await session.execute(select(Task).where(Task.id == data["edit_id"]))
        task = result.scalar_one_or_none()
        if task:
            task.due_date = due_date
            await session.commit()
    await state.clear()
    await message.answer(
        f"✅ Дата задачи: {due_date.strftime('%d.%m.%Y')}",
        reply_markup=kb_main_menu()
    )


@router.callback_query(F.data.startswith("edit_task_priority:"))
async def edit_task_priority_start(callback: CallbackQuery) -> None:
    task_id = int(callback.data.split(":")[1])
    await callback.message.edit_text(
        "🚦 Выбери <b>приоритет</b>:",
        reply_markup=kb_priority(task_id),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("set_priority:"))
async def set_priority_save(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    task_id, priority = int(parts[1]), int(parts[2])
    async with async_session_factory() as session:
        result = await session.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one_or_none()
        if task:
            task.priority = priority
            await session.commit()
    label = PRIORITY_LABELS.get(priority, "—")
    await callback.message.edit_text(f"✅ Приоритет: {label}", reply_markup=kb_main_menu())
    await callback.answer()