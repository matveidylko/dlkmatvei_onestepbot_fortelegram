"""
stats_service.py — Централизованное обновление DailyStats
Вызывается из habit, task, focus хендлеров.
"""
from datetime import date as date_type
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import DailyStats


async def _get_or_create(session: AsyncSession, user_id: int) -> DailyStats:
    today = date_type.today()
    result = await session.execute(
        select(DailyStats).where(DailyStats.user_id == user_id, DailyStats.date == today)
    )
    stats = result.scalar_one_or_none()
    if not stats:
        stats = DailyStats(user_id=user_id, date=today)
        session.add(stats)
        await session.flush()
    return stats


async def record_habit_done(session: AsyncSession, user_id: int) -> None:
    stats = await _get_or_create(session, user_id)
    stats.completed_habits = (stats.completed_habits or 0) + 1
    await session.commit()


async def record_habit_skip(session: AsyncSession, user_id: int) -> None:
    stats = await _get_or_create(session, user_id)
    stats.skipped_habits = (stats.skipped_habits or 0) + 1
    await session.commit()


async def record_task_done(session: AsyncSession, user_id: int) -> None:
    stats = await _get_or_create(session, user_id)
    stats.completed_tasks = (stats.completed_tasks or 0) + 1
    await session.commit()


async def record_focus(session: AsyncSession, user_id: int, minutes: int) -> None:
    stats = await _get_or_create(session, user_id)
    stats.focus_minutes = (stats.focus_minutes or 0) + minutes
    await session.commit()