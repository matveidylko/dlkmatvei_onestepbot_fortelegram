from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Goal


async def get_user_goals(session: AsyncSession, user_id: int) -> list[Goal]:
    result = await session.execute(
        select(Goal)
        .where(Goal.user_id == user_id, Goal.is_active == True)
        .order_by(Goal.created_at.desc())
    )
    return list(result.scalars().all())


async def create_goal(
    session: AsyncSession,
    user_id: int,
    title: str,
    description: str | None,
    goal_type: str,
    deadline=None,
    tags: str | None = None,
) -> Goal:
    goal = Goal(
        user_id=user_id,
        title=title,
        description=description,
        type=goal_type,
        tags=tags,
        deadline=deadline,
    )
    session.add(goal)
    await session.commit()
    await session.refresh(goal)
    return goal


async def achieve_goal(session: AsyncSession, goal_id: int, user_id: int) -> bool:
    result = await session.execute(
        select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
    )
    goal = result.scalar_one_or_none()
    if not goal:
        return False
    goal.is_achieved = True
    goal.is_active = False
    await session.commit()
    return True


async def delete_goal(session: AsyncSession, goal_id: int, user_id: int) -> bool:
    result = await session.execute(
        select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
    )
    goal = result.scalar_one_or_none()
    if not goal:
        return False
    goal.is_active = False
    await session.commit()
    return True