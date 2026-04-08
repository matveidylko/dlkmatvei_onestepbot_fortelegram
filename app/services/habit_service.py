from datetime import date as date_type

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Habit, HabitLog


async def get_user_habits(session: AsyncSession, user_id: int) -> list[Habit]:
    result = await session.execute(
        select(Habit)
        .where(Habit.user_id == user_id, Habit.is_active == True)
        .order_by(Habit.created_at.desc())
    )
    return list(result.scalars().all())


async def create_habit(
    session: AsyncSession,
    user_id: int,
    action: str,
    remind_at: str | None = None,
    duration_minutes: int | None = None,
    repeat_days: str | None = None,
) -> Habit:
    habit = Habit(
        user_id=user_id,
        action=action,
        remind_at=remind_at,
        duration_minutes=duration_minutes,
        repeat_days=repeat_days,
    )
    session.add(habit)
    await session.commit()
    await session.refresh(habit)
    return habit


async def mark_habit_done(session: AsyncSession, habit_id: int, user_id: int) -> Habit | None:
    """Отмечает привычку выполненной сегодня и обновляет streak."""
    result = await session.execute(
        select(Habit).where(Habit.id == habit_id, Habit.user_id == user_id)
    )
    habit = result.scalar_one_or_none()
    if not habit:
        return None

    today = date_type.today()

    # Проверяем — не отмечена ли уже сегодня
    log_result = await session.execute(
        select(HabitLog).where(
            HabitLog.habit_id == habit_id,
            HabitLog.date == today
        )
    )
    existing = log_result.scalar_one_or_none()
    if existing and existing.completed:
        return habit  # уже выполнено

    if existing:
        existing.completed = True
    else:
        session.add(HabitLog(habit_id=habit_id, date=today, completed=True))

    # Обновляем streak
    habit.streak_current += 1
    habit.streak_total += 1
    habit.skip_count = 0

    await session.commit()
    await session.refresh(habit)
    return habit


async def mark_habit_skipped(session: AsyncSession, habit_id: int) -> Habit | None:
    """Вызывается планировщиком если привычка не выполнена за день."""
    result = await session.execute(select(Habit).where(Habit.id == habit_id))
    habit = result.scalar_one_or_none()
    if not habit:
        return None

    today = date_type.today()
    log_result = await session.execute(
        select(HabitLog).where(HabitLog.habit_id == habit_id, HabitLog.date == today)
    )
    existing = log_result.scalar_one_or_none()

    # Если уже выполнена — не трогаем
    if existing and existing.completed:
        return habit

    if not existing:
        session.add(HabitLog(habit_id=habit_id, date=today, completed=False))

    habit.streak_current = 0
    habit.skip_count += 1

    await session.commit()
    return habit


async def delete_habit(session: AsyncSession, habit_id: int, user_id: int) -> bool:
    result = await session.execute(
        select(Habit).where(Habit.id == habit_id, Habit.user_id == user_id)
    )
    habit = result.scalar_one_or_none()
    if not habit:
        return False
    habit.is_active = False
    await session.commit()
    return True