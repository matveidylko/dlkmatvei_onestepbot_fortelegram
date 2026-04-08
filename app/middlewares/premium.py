"""
premium.py — Проверки лимитов free/premium

Free лимиты:
  Привычки  — до 5
  Цели      — до 3
  Задачи    — до 20 активных
  Экспорт   — только CSV
  Брифинг   — недоступен
"""
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import Goal, Habit, Task, User

FREE_LIMITS = {"habits": 5, "goals": 3, "tasks": 20}


async def can_add_habit(session: AsyncSession, user: User) -> tuple[bool, str]:
    if user.subscription_status == "premium":
        return True, ""
    count = await session.scalar(
        select(func.count(Habit.id)).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    if count >= FREE_LIMITS["habits"]:
        return False, (
            f"⭐️ <b>Лимит Free:</b> не более {FREE_LIMITS['habits']} привычек.\n"
            "Оформи <b>Premium</b> для неограниченного доступа!"
        )
    return True, ""


async def can_add_goal(session: AsyncSession, user: User) -> tuple[bool, str]:
    if user.subscription_status == "premium":
        return True, ""
    count = await session.scalar(
        select(func.count(Goal.id)).where(Goal.user_id == user.id, Goal.is_active == True)
    )
    if count >= FREE_LIMITS["goals"]:
        return False, (
            f"⭐️ <b>Лимит Free:</b> не более {FREE_LIMITS['goals']} целей.\n"
            "Оформи <b>Premium</b> чтобы снять ограничение!"
        )
    return True, ""


async def can_add_task(session: AsyncSession, user: User) -> tuple[bool, str]:
    if user.subscription_status == "premium":
        return True, ""
    count = await session.scalar(
        select(func.count(Task.id)).where(Task.user_id == user.id, Task.is_done == False)
    )
    if count >= FREE_LIMITS["tasks"]:
        return False, (
            f"⭐️ <b>Лимит Free:</b> не более {FREE_LIMITS['tasks']} активных задач.\n"
            "Оформи <b>Premium</b> для неограниченного доступа!"
        )
    return True, ""


async def can_use_pdf(user: User) -> tuple[bool, str]:
    if user.subscription_status == "premium":
        return True, ""
    return False, "⭐️ <b>PDF-отчёт — функция Premium.</b>\nCSV-экспорт доступен бесплатно!"


async def can_use_briefing(user: User) -> tuple[bool, str]:
    if user.subscription_status == "premium":
        return True, ""
    return False, "⭐️ <b>Утренний брифинг — функция Premium.</b>\nОформи подписку чтобы получать план на день!"


def kb_upgrade():
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    b = InlineKeyboardBuilder()
    b.button(text="⭐️ Оформить Premium", callback_data="menu:premium")
    b.button(text="◀️ Назад",            callback_data="back:main")
    b.adjust(1)
    return b.as_markup()