"""
subtasks.py — Подзадачи
Добавление, отметка выполненными, удаление подзадач
"""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import Subtask, Task
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()


class SubtaskStates(StatesGroup):
    entering_action = State()


def kb_subtasks(task_id: int, subtasks: list[Subtask]):
    builder = InlineKeyboardBuilder()
    for s in subtasks:
        icon = "✅" if s.is_done else "⬜️"
        builder.button(text=f"{icon} {s.action}", callback_data=f"toggle_subtask:{s.id}:{task_id}")
    builder.button(text="➕ Добавить шаг",  callback_data=f"add_subtask:{task_id}")
    builder.button(text="✏️ Редактировать", callback_data=f"edit_task:{task_id}")
    builder.button(text="◀️ Назад",         callback_data=f"view_task:{task_id}")
    builder.adjust(1)
    return builder.as_markup()


@router.callback_query(F.data.startswith("subtasks:"))
async def show_subtasks(callback: CallbackQuery) -> None:
    task_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        task_result = await session.execute(select(Task).where(Task.id == task_id))
        task = task_result.scalar_one_or_none()
        subs_result = await session.execute(
            select(Subtask).where(Subtask.task_id == task_id).order_by(Subtask.created_at)
        )
        subtasks = list(subs_result.scalars().all())

    if not task:
        await callback.answer("Задача не найдена")
        return

    done = sum(1 for s in subtasks if s.is_done)
    total = len(subtasks)
    progress = f" ({done}/{total})" if total else ""

    await callback.message.edit_text(
        f"📋 <b>{task.action}</b>{progress}\n\n"
        f"{'Подзадачи:' if subtasks else 'Подзадач пока нет. Добавь первый шаг!'}",
        reply_markup=kb_subtasks(task_id, subtasks),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("add_subtask:"))
async def add_subtask_start(callback: CallbackQuery, state: FSMContext) -> None:
    task_id = int(callback.data.split(":")[1])
    await state.update_data(task_id=task_id)
    await callback.message.edit_text(
        "➕ Напиши <b>шаг задачи</b>:\n<i>Например: Найти информацию, Написать черновик</i>",
        parse_mode="HTML"
    )
    await state.set_state(SubtaskStates.entering_action)
    await callback.answer()


@router.message(SubtaskStates.entering_action)
async def add_subtask_save(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    task_id = data["task_id"]
    async with async_session_factory() as session:
        subtask = Subtask(task_id=task_id, action=message.text.strip())
        session.add(subtask)
        await session.commit()
        subs_result = await session.execute(
            select(Subtask).where(Subtask.task_id == task_id).order_by(Subtask.created_at)
        )
        subtasks = list(subs_result.scalars().all())
        task_result = await session.execute(select(Task).where(Task.id == task_id))
        task = task_result.scalar_one_or_none()

    await state.clear()
    done = sum(1 for s in subtasks if s.is_done)
    await message.answer(
        f"✅ Шаг добавлен!\n\n📋 <b>{task.action}</b> ({done}/{len(subtasks)})",
        reply_markup=kb_subtasks(task_id, subtasks),
        parse_mode="HTML"
    )


@router.callback_query(F.data.startswith("toggle_subtask:"))
async def toggle_subtask(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    subtask_id, task_id = int(parts[1]), int(parts[2])
    async with async_session_factory() as session:
        result = await session.execute(select(Subtask).where(Subtask.id == subtask_id))
        subtask = result.scalar_one_or_none()
        if subtask:
            subtask.is_done = not subtask.is_done
            await session.commit()
        subs_result = await session.execute(
            select(Subtask).where(Subtask.task_id == task_id).order_by(Subtask.created_at)
        )
        subtasks = list(subs_result.scalars().all())
        task_result = await session.execute(select(Task).where(Task.id == task_id))
        task = task_result.scalar_one_or_none()

    done = sum(1 for s in subtasks if s.is_done)
    total = len(subtasks)
    await callback.message.edit_text(
        f"📋 <b>{task.action}</b> ({done}/{total})",
        reply_markup=kb_subtasks(task_id, subtasks),
        parse_mode="HTML"
    )
    await callback.answer("✅" if subtask.is_done else "↩️")