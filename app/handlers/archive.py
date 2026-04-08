"""
archive.py — Архив выполненных задач и достигнутых целей
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import Goal, Task, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()

PAGE_SIZE = 10


def kb_archive(tab: str, page: int, has_next: bool):
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Задачи" if tab != "tasks" else "▶ Задачи", callback_data="arch:tasks:0")
    builder.button(text="🎯 Цели"  if tab != "goals" else "▶ Цели",   callback_data="arch:goals:0")
    builder.adjust(2)
    if page > 0:
        builder.button(text="◀️ Назад", callback_data=f"arch:{tab}:{page-1}")
    if has_next:
        builder.button(text="Вперёд ▶️", callback_data=f"arch:{tab}:{page+1}")
    if page > 0 or has_next:
        builder.adjust(2, 2)
    builder.button(text="🏠 Меню", callback_data="back:main")
    return builder.as_markup()


@router.message(Command("archive"))
async def cmd_archive(message: Message) -> None:
    await _show_archive(message, "tasks", 0)


@router.callback_query(F.data == "menu:archive")
async def menu_archive(callback: CallbackQuery) -> None:
    await _show_archive(callback.message, "tasks", 0, edit=True)
    await callback.answer()


@router.callback_query(F.data.startswith("arch:"))
async def arch_page(callback: CallbackQuery) -> None:
    _, tab, page = callback.data.split(":")
    await _show_archive(callback.message, tab, int(page), edit=True)
    await callback.answer()


async def _show_archive(message, tab: str, page: int, edit: bool = False) -> None:
    tg_id = message.chat.id if hasattr(message, 'chat') else message.from_user.id
    offset = page * PAGE_SIZE

    async with async_session_factory() as session:
        user_result = await session.execute(select(User).where(User.telegram_id == tg_id))
        user = user_result.scalar_one_or_none()
        if not user:
            return

        if tab == "tasks":
            result = await session.execute(
                select(Task)
                .where(Task.user_id == user.id, Task.is_done == True)
                .order_by(Task.created_at.desc())
                .offset(offset).limit(PAGE_SIZE + 1)
            )
            items = list(result.scalars().all())
            has_next = len(items) > PAGE_SIZE
            items = items[:PAGE_SIZE]
            lines = [f"📦 <b>Архив задач</b> (стр. {page+1})\n"]
            for t in items:
                date_str = f" · {t.due_date.strftime('%d.%m')}" if t.due_date else ""
                lines.append(f"✅ {t.action}{date_str}")
            if not items:
                lines.append("Выполненных задач нет.")

        else:  # goals
            result = await session.execute(
                select(Goal)
                .where(Goal.user_id == user.id, Goal.is_achieved == True)
                .order_by(Goal.created_at.desc())
                .offset(offset).limit(PAGE_SIZE + 1)
            )
            items = list(result.scalars().all())
            has_next = len(items) > PAGE_SIZE
            items = items[:PAGE_SIZE]
            lines = [f"📦 <b>Архив целей</b> (стр. {page+1})\n"]
            for g in items:
                lines.append(f"🏆 {g.title}")
            if not items:
                lines.append("Достигнутых целей нет.")

    text = "\n".join(lines)
    kb = kb_archive(tab, page, has_next)
    if edit:
        await message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    else:
        await message.answer(text, reply_markup=kb, parse_mode="HTML")