from datetime import date as date_type
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import Task, DailyStats


async def get_user_tasks(session: AsyncSession, user_id: int, only_active: bool = True) -> list[Task]:
    q = select(Task).where(Task.user_id == user_id)
    if only_active:
        q = q.where(Task.is_done == False)
    result = await session.execute(q.order_by(Task.due_date.asc().nullslast(), Task.created_at.desc()))
    return list(result.scalars().all())


async def create_task(
    session: AsyncSession,
    user_id: int,
    action: str,
    remind_at: Optional[str] = None,
    goal_id: Optional[int] = None,
    due_date: Optional[date_type] = None,
    priority: int = 2,
    tags: Optional[str] = None,
    recurring: Optional[str] = None,     # "daily" | "weekly" | "monthly" | None
    repeat_days: Optional[str] = None,   # "mon,wed,fri"
    parent_task_id: Optional[int] = None,
) -> Task:
    task = Task(
        user_id=user_id,
        action=action,
        remind_at=remind_at,
        goal_id=goal_id,
        due_date=due_date,
        priority=priority,
        tags=tags,
        recurring=recurring,
        repeat_days=repeat_days,
        parent_task_id=parent_task_id,
    )
    session.add(task)
    await session.commit()
    await session.refresh(task)
    return task


async def mark_task_done(session: AsyncSession, task_id: int, user_id: int) -> Task | None:
    result = await session.execute(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    task   = result.scalar_one_or_none()
    if not task:
        return None
    task.is_done = True
    # Обновляем DailyStats
    today = date_type.today()
    stats_r = await session.execute(
        select(DailyStats).where(DailyStats.user_id == user_id, DailyStats.date == today)
    )
    stats = stats_r.scalar_one_or_none()
    if stats:
        stats.completed_tasks = (stats.completed_tasks or 0) + 1
    else:
        session.add(DailyStats(user_id=user_id, date=today, completed_tasks=1))
    await session.commit()
    await session.refresh(task)
    return task


async def delete_task(session: AsyncSession, task_id: int, user_id: int) -> bool:
    result = await session.execute(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    task   = result.scalar_one_or_none()
    if not task:
        return False
    await session.delete(task)
    await session.commit()
    return True