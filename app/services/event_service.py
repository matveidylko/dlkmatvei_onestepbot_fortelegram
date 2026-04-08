from datetime import date as date_type
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import Event


async def get_user_events(session: AsyncSession, user_id: int) -> list[Event]:
    result = await session.execute(
        select(Event)
        .where(Event.user_id == user_id, Event.is_active == True)
        .order_by(Event.event_date.asc().nullslast(), Event.created_at.desc())
    )
    return list(result.scalars().all())


async def create_event(
    session: AsyncSession,
    user_id: int,
    action: str,
    event_date: Optional[date_type] = None,
    event_time: Optional[str] = None,
    remind_before: Optional[int] = 15,
    repeat_days: Optional[str] = None,
    repeat_freq: Optional[str] = None,
) -> Event:
    # remind_at вычисляем из event_time и remind_before
    remind_at = None
    if event_time and remind_before:
        try:
            h, m = map(int, event_time.split(":"))
            total = h * 60 + m - remind_before
            if total >= 0:
                remind_at = f"{total // 60:02d}:{total % 60:02d}"
        except Exception:
            pass

    event = Event(
        user_id=user_id,
        action=action,
        event_date=event_date,
        event_time=event_time,
        remind_before=remind_before,
        remind_at=remind_at,
        repeat_days=repeat_days,
        repeat_freq=repeat_freq,
    )
    session.add(event)
    await session.commit()
    await session.refresh(event)
    return event


async def delete_event(session: AsyncSession, event_id: int, user_id: int) -> bool:
    result = await session.execute(
        select(Event).where(Event.id == event_id, Event.user_id == user_id)
    )
    event = result.scalar_one_or_none()
    if not event:
        return False
    event.is_active = False
    await session.commit()
    return True