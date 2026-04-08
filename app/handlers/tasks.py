import re
from datetime import date, timedelta

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from app.database.models import Task, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.keyboards.tasks_kb import kb_choose_goal, kb_quick_date, kb_task_actions, kb_tasks_list
from app.services.goal_service import get_user_goals
from app.services.task_service import create_task, delete_task, get_user_tasks, mark_task_done
from app.states.states import TaskStates
from app.utils.parsers import parse_date_or_error, parse_time_or_error

router = Router()


async def _get_user(session, tg_id: int):
    r = await session.execute(select(User).where(User.telegram_id == tg_id))
    return r.scalar_one_or_none()

@router.callback_query(F.data == "menu:tasks")
async def show_tasks(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        tasks = await get_user_tasks(session, user.id)
    text = f"✅ <b>Задачи</b> ({len(tasks)}):" if tasks else "✅ <b>Задач пока нет</b>\nДобавь первую!"
    await callback.message.edit_text(text, reply_markup=kb_tasks_list(tasks), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("view_task:"))
async def view_task(callback: CallbackQuery) -> None:
    task_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        result = await session.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one_or_none()
    if not task:
        await callback.answer("Задача не найдена")
        return

    # Приоритет
    pmap = {1: ("🔴", "Высокий"), 2: ("🟡", "Средний"), 3: ("🟢", "Низкий")}
    p_icon, p_label = pmap.get(task.priority, ("⬜", "Без приоритета"))

    # Дедлайн со статусом
    from datetime import date as _date
    today = _date.today()
    if task.is_done:
        date_line = "✅ Выполнена"
    elif task.due_date:
        delta = (task.due_date - today).days
        if delta < 0:
            date_line = f"🚨 Просрочено на {abs(delta)} дн. ({task.due_date.strftime('%d.%m')})"
        elif delta == 0:
            date_line = f"⚡️ Срок сегодня!"
        elif delta == 1:
            date_line = f"⚠️ Завтра ({task.due_date.strftime('%d.%m')})"
        elif delta <= 3:
            date_line = f"📅 Через {delta} дня ({task.due_date.strftime('%d.%m')})"
        else:
            date_line = f"📅 {task.due_date.strftime('%d.%m.%Y')}"
    else:
        date_line = "📅 Без срока"

    # Теги
    tags_str = ""
    if task.tags:
        tags_list = [t.strip() for t in task.tags.split(",") if t.strip()]
        tags_str = "\n🏷 " + "  ".join(tags_list)

    # Подзадачи (если есть)
    goal_str = ""
    if task.goal_id:
        goal_str = "\n🎯 Привязана к цели"

    time_str = task.remind_at or "—"

    # Повторение
    recurring_map = {"daily": "🔁 Каждый день", "weekly": "🔁 Каждую неделю", "monthly": "🔁 Каждый месяц"}
    rec_str = ""
    if getattr(task, "recurring", None):
        rec_str = f"\n{recurring_map.get(task.recurring, '🔁 ' + task.recurring)}"

    # Подзадачи — показываем inline
    from app.database.models import Subtask
    async with async_session_factory() as _s2:
        subs_r = await _s2.execute(
            select(Subtask).where(Subtask.task_id == task_id).order_by(Subtask.id)
        )
        subtasks = list(subs_r.scalars().all())

    sub_lines = ""
    if subtasks:
        done_s = sum(1 for s in subtasks if s.is_done)
        sub_bar = "█" * round(done_s / len(subtasks) * 10) + "░" * (10 - round(done_s / len(subtasks) * 10))
        sub_lines = f"\n\n📋 <b>Шаги</b> {done_s}/{len(subtasks)}  <code>{sub_bar}</code>"
        for s in subtasks:
            icon_s = "✅" if s.is_done else "⬜"
            sub_lines += f"\n  {icon_s} {s.action}"

    # Строим карточку только из непустых строк
    card_lines = [f"{p_icon} <b>{task.action}</b>", ""]
    card_lines.append(date_line)
    if time_str != "—":
        card_lines.append(f"⏰ {time_str}")
    if rec_str:
        card_lines.append(rec_str.strip())
    if goal_str:
        card_lines.append(goal_str.strip())
    if tags_str:
        card_lines.append(tags_str.strip())
    if sub_lines:
        card_lines.append(sub_lines.strip())
    card_text = "\n".join(line for line in card_lines if line is not None)

    await callback.message.edit_text(
        card_text,
        reply_markup=kb_task_actions(task_id, task.is_done, subtasks),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Добавление задачи ────────────────────────────────────────────────────────

@router.callback_query(F.data == "add_task")
async def add_task_start(callback: CallbackQuery, state: FSMContext) -> None:
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    b = InlineKeyboardBuilder()
    b.button(text="❌ Отмена", callback_data="back:main")
    await callback.message.edit_text(
        "✅ <b>Новая задача</b>\n\n"
        "Что нужно сделать?\n"
        "<i>Позвонить Ивану · Сдать отчёт · Купить продукты</i>",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(TaskStates.entering_action)
    await callback.answer()


@router.message(TaskStates.entering_action)
async def task_action(message: Message, state: FSMContext) -> None:
    action = message.text.strip()
    await state.update_data(action=action)
    await message.answer("📅 Когда?", reply_markup=kb_quick_date())
    await state.set_state(TaskStates.entering_time)


# ─── Быстрый выбор даты ───────────────────────────────────────────────────────

@router.callback_query(TaskStates.entering_time, F.data.startswith("task_date:"))
async def task_quick_date(callback: CallbackQuery, state: FSMContext) -> None:
    preset = callback.data.split(":")[1]
    today = date.today()

    if preset == "today":
        due_date = today
    elif preset == "tomorrow":
        due_date = today + timedelta(days=1)
    elif preset == "week":
        due_date = today + timedelta(weeks=1)
    elif preset == "none":
        due_date = None
    else:  # custom
        await callback.message.edit_text(
            "✏️ Введи дату:\n"
            "<i>01.03.26 / 1.3.2026 / через неделю</i>",
            parse_mode="HTML"
        )
        await callback.answer()
        return

    await state.update_data(due_date=due_date.isoformat() if due_date else None)
    await callback.message.edit_text(
        "⏰ Время напоминания?  <i>9:00 или « - »</i>",
        parse_mode="HTML"
    )
    await state.set_state(TaskStates.entering_time)
    await callback.answer()


@router.message(TaskStates.entering_time)
async def task_date_custom(message: Message, state: FSMContext) -> None:
    data = await state.get_data()

    # Если due_date уже установлен — это ввод времени
    if "due_date" in data:
        remind_at, error = parse_time_or_error(message.text.strip())
        if error:
            await message.answer(error, parse_mode="HTML")
            return
        await state.update_data(remind_at=remind_at)
        await _ask_goal(message, state)
        return

    # Иначе — ввод кастомной даты
    due_date, error = parse_date_or_error(message.text.strip())
    if error:
        await message.answer(error, parse_mode="HTML")
        return

    await state.update_data(due_date=due_date.isoformat() if due_date else None)
    await message.answer(
        "⏰ В какое время напомнить?\n"
        "<i>9:00 / 9.00 / 900 — или «-» без напоминания</i>",
        parse_mode="HTML"
    )


async def _ask_goal(message: Message, state: FSMContext) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, message.from_user.id)
        goals = await get_user_goals(session, user.id)
    if goals:
        await message.answer("🎯 Привязать к цели?", reply_markup=kb_choose_goal(goals))
        await state.set_state(TaskStates.choosing_goal)
    else:
        await _save_task(message, state, goal_id=None)


@router.callback_query(TaskStates.choosing_goal, F.data.startswith("task_goal:"))
async def task_choose_goal(callback: CallbackQuery, state: FSMContext) -> None:
    raw = callback.data.split(":")[1]
    goal_id = None if raw == "none" else int(raw)
    await _save_task(callback.message, state, goal_id=goal_id, user_tg_id=callback.from_user.id)
    await callback.answer()


async def _save_task(message, state, goal_id, user_tg_id=None) -> None:
    data = await state.get_data()
    tg_id = user_tg_id or message.chat.id
    due_date = date.fromisoformat(data["due_date"]) if data.get("due_date") else None

    async with async_session_factory() as session:
        user = await _get_user(session, tg_id)
        task = await create_task(
            session, user_id=user.id,
            action=data["action"],
            remind_at=data.get("remind_at"),
            goal_id=goal_id,
            due_date=due_date,
        )
        from app.scheduler.jobs import register_task_reminder
        register_task_reminder(message.bot if hasattr(message, 'bot') else None, task, user)

    await state.clear()
    date_str = f" на {due_date.strftime('%d.%m.%Y')}" if due_date else ""
    await message.answer(
        f"✅ Задача <b>«{task.action}»</b>{date_str} добавлена!",
        reply_markup=kb_main_menu(),
        parse_mode="HTML"
    )


# ─── Выполнено / Удалить ──────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("done_task:"))
async def on_done_task(callback: CallbackQuery) -> None:
    from app.services.achievements import check_and_award, format_achievement
    task_id = int(callback.data.split(":")[1])
    new_achievements = []
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        task = await mark_task_done(session, task_id, user.id)
        if task and user:
            from app.services.stats_service import record_task_done
            await record_task_done(session, user.id)
            new_achievements = await check_and_award(session, user, "task_done")
    if task:
        await callback.message.edit_text(
            f"✅ <b>{task.action}</b> — выполнено! 🎉",
            reply_markup=kb_main_menu(), parse_mode="HTML"
        )
    await callback.answer("✅ Готово!")
    for code in new_achievements:
        if code == "__premium_granted__":
            await callback.message.answer(
                "⭐️ <b>За достижение тебе выдан Premium на 7 дней!</b>\n\nВсе Premium-функции уже доступны 🎊",
                parse_mode="HTML"
            )
            continue
        await callback.message.answer(
            f"🎉 <b>Новое достижение!</b>\n{format_achievement(code)}", parse_mode="HTML"
        )


@router.callback_query(F.data.startswith("delete_task:"))
async def on_delete_task(callback: CallbackQuery) -> None:
    task_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        await delete_task(session, task_id, user.id)
    await callback.message.edit_text("🗑 Задача удалена.", reply_markup=kb_main_menu())
    await callback.answer()