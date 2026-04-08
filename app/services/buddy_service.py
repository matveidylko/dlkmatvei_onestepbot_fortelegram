"""
buddy_service.py — Бизнес-логика Buddy System

Функции:
- Поиск пользователя по username/telegram_id
- Создание и управление парами
- Создание и трекинг совместных вызовов
- Уведомления партнёру
"""
from datetime import date as date_type, datetime, timedelta
from typing import Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    BuddyChallenge, BuddyChallengeLog, BuddyPair, BuddyStatus,
    DailyStats, Habit, HabitLog, User,
)


# ─── Поиск пользователя ───────────────────────────────────────────────────────

async def find_user_by_username(session: AsyncSession, username: str) -> Optional[User]:
    """Ищет пользователя по @username (без @)."""
    username = username.lstrip("@").strip()
    r = await session.execute(
        select(User).where(User.username == username)
    )
    return r.scalar_one_or_none()


async def find_user_by_id(session: AsyncSession, telegram_id: int) -> Optional[User]:
    r = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return r.scalar_one_or_none()


# ─── Пары ────────────────────────────────────────────────────────────────────

async def get_active_pair(session: AsyncSession, user_id: int) -> Optional[BuddyPair]:
    """Возвращает активную пару пользователя (если есть)."""
    r = await session.execute(
        select(BuddyPair).where(
            and_(
                BuddyPair.status == BuddyStatus.active,
                or_(
                    BuddyPair.requester_id == user_id,
                    BuddyPair.partner_id   == user_id,
                )
            )
        )
    )
    return r.scalar_one_or_none()


async def get_pending_requests(session: AsyncSession, user_id: int) -> list[BuddyPair]:
    """Входящие запросы на партнёрство."""
    r = await session.execute(
        select(BuddyPair).where(
            BuddyPair.partner_id == user_id,
            BuddyPair.status     == BuddyStatus.pending,
        )
    )
    return list(r.scalars().all())


async def send_buddy_request(
    session: AsyncSession,
    requester: User,
    partner: User,
) -> tuple[bool, str]:
    """Отправляет запрос на партнёрство. Возвращает (успех, сообщение)."""
    if requester.id == partner.id:
        return False, "Нельзя добавить себя в партнёры 😅"

    # Проверяем — нет ли уже активной пары
    existing = await get_active_pair(session, requester.id)
    if existing:
        return False, "У тебя уже есть активный партнёр. Сначала заверши текущее партнёрство."

    partner_pair = await get_active_pair(session, partner.id)
    if partner_pair:
        return False, f"У {partner.name or partner.username} уже есть активный партнёр."

    # Проверяем — нет ли уже pending запроса
    r = await session.execute(
        select(BuddyPair).where(
            or_(
                and_(BuddyPair.requester_id == requester.id, BuddyPair.partner_id == partner.id),
                and_(BuddyPair.requester_id == partner.id,   BuddyPair.partner_id == requester.id),
            ),
            BuddyPair.status == BuddyStatus.pending,
        )
    )
    if r.scalar_one_or_none():
        return False, "Запрос уже отправлен, ждём ответа."

    pair = BuddyPair(
        requester_id=requester.id,
        partner_id=partner.id,
        status=BuddyStatus.pending,
    )
    session.add(pair)
    await session.commit()
    await session.refresh(pair)
    return True, str(pair.id)


async def accept_request(session: AsyncSession, pair_id: int, user_id: int) -> bool:
    r = await session.execute(
        select(BuddyPair).where(
            BuddyPair.id         == pair_id,
            BuddyPair.partner_id == user_id,
            BuddyPair.status     == BuddyStatus.pending,
        )
    )
    pair = r.scalar_one_or_none()
    if not pair:
        return False
    pair.status      = BuddyStatus.active
    pair.accepted_at = datetime.now()
    await session.commit()
    return True


async def decline_request(session: AsyncSession, pair_id: int, user_id: int) -> bool:
    r = await session.execute(
        select(BuddyPair).where(
            BuddyPair.id         == pair_id,
            BuddyPair.partner_id == user_id,
            BuddyPair.status     == BuddyStatus.pending,
        )
    )
    pair = r.scalar_one_or_none()
    if not pair:
        return False
    pair.status = BuddyStatus.declined
    await session.commit()
    return True


async def end_partnership(session: AsyncSession, user_id: int) -> bool:
    pair = await get_active_pair(session, user_id)
    if not pair:
        return False
    pair.status   = BuddyStatus.ended
    pair.ended_at = datetime.now()
    # Завершаем все активные вызовы этой пары
    challenges_r = await session.execute(
        select(BuddyChallenge).where(
            BuddyChallenge.pair_id   == pair.id,
            BuddyChallenge.is_active == True,
        )
    )
    for ch in challenges_r.scalars().all():
        ch.is_active = False
    await session.commit()
    return True


async def get_partner(session: AsyncSession, user_id: int) -> Optional[User]:
    """Возвращает объект партнёра по активной паре."""
    pair = await get_active_pair(session, user_id)
    if not pair:
        return None
    partner_id = pair.partner_id if pair.requester_id == user_id else pair.requester_id
    r = await session.execute(select(User).where(User.id == partner_id))
    return r.scalar_one_or_none()


# ─── Вызовы ───────────────────────────────────────────────────────────────────

async def create_challenge(
    session: AsyncSession,
    pair: BuddyPair,
    creator: User,
    title: str,
    days: int,
    description: str = "",
) -> BuddyChallenge:
    today = date_type.today()
    ch = BuddyChallenge(
        pair_id=pair.id,
        title=title,
        description=description or None,
        days=days,
        start_date=today,
        end_date=today + timedelta(days=days - 1),
        is_active=True,
        created_by=creator.id,
    )
    session.add(ch)
    await session.commit()
    await session.refresh(ch)
    return ch


async def get_active_challenges(session: AsyncSession, pair_id: int) -> list[BuddyChallenge]:
    today = date_type.today()
    r = await session.execute(
        select(BuddyChallenge).where(
            BuddyChallenge.pair_id   == pair_id,
            BuddyChallenge.is_active == True,
            BuddyChallenge.end_date  >= today,
        ).order_by(BuddyChallenge.created_at.desc())
    )
    return list(r.scalars().all())


async def mark_challenge_done(
    session: AsyncSession,
    challenge_id: int,
    user_id: int,
    note: str = "",
) -> tuple[bool, str]:
    """Отмечает выполнение вызова за сегодня. Возвращает (success, message)."""
    today = date_type.today()

    # Проверяем — не отмечено ли уже
    r = await session.execute(
        select(BuddyChallengeLog).where(
            BuddyChallengeLog.challenge_id == challenge_id,
            BuddyChallengeLog.user_id      == user_id,
            BuddyChallengeLog.date         == today,
        )
    )
    if r.scalar_one_or_none():
        return False, "already_done"

    log = BuddyChallengeLog(
        challenge_id=challenge_id,
        user_id=user_id,
        date=today,
        completed=True,
        note=note or None,
    )
    session.add(log)
    await session.commit()
    return True, "ok"


async def get_challenge_progress(
    session: AsyncSession,
    challenge: BuddyChallenge,
    pair: BuddyPair,
) -> dict:
    """
    Возвращает прогресс вызова для обоих участников.
    {
      requester_id: int, partner_id: int,
      req_done: int, part_done: int,    # дней выполнено
      total_days: int,
      req_today: bool, part_today: bool,
      logs: list[BuddyChallengeLog]
    }
    """
    logs_r = await session.execute(
        select(BuddyChallengeLog).where(
            BuddyChallengeLog.challenge_id == challenge.id,
            BuddyChallengeLog.completed    == True,
        )
    )
    logs = list(logs_r.scalars().all())
    today = date_type.today()

    req_done  = sum(1 for l in logs if l.user_id == pair.requester_id)
    part_done = sum(1 for l in logs if l.user_id == pair.partner_id)
    req_today  = any(l.user_id == pair.requester_id and l.date == today for l in logs)
    part_today = any(l.user_id == pair.partner_id   and l.date == today for l in logs)

    days_passed = (today - challenge.start_date).days + 1
    total_days  = challenge.days

    return {
        "requester_id": pair.requester_id,
        "partner_id":   pair.partner_id,
        "req_done":     req_done,
        "part_done":    part_done,
        "days_passed":  days_passed,
        "total_days":   total_days,
        "req_today":    req_today,
        "part_today":   part_today,
        "logs":         logs,
    }


async def get_buddy_stats(session: AsyncSession, user_id: int, partner_id: int) -> dict:
    """Сравнение статистики двух пользователей за последние 7 дней."""
    today    = date_type.today()
    week_ago = today - timedelta(days=6)

    async def _week_stats(uid: int) -> dict:
        r = await session.execute(
            select(DailyStats).where(
                DailyStats.user_id == uid,
                DailyStats.date    >= week_ago,
                DailyStats.date    <= today,
            )
        )
        rows = list(r.scalars().all())
        done_h = sum(s.completed_habits or 0 for s in rows)
        skip_h = sum(s.skipped_habits   or 0 for s in rows)
        done_t = sum(s.completed_tasks  or 0 for s in rows)
        focus  = sum(s.focus_minutes    or 0 for s in rows)
        total  = done_h + skip_h
        pct    = round(done_h / total * 100) if total > 0 else 0
        return {"habits_pct": pct, "tasks": done_t, "focus": focus, "done_h": done_h, "skip_h": skip_h}

    me      = await _week_stats(user_id)
    partner = await _week_stats(partner_id)

    # Streak Wars — лучшие стрики
    me_habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user_id, Habit.is_active == True)
        .order_by(Habit.streak_current.desc()).limit(1)
    )
    me_best = me_habits_r.scalars().first()

    p_habits_r = await session.execute(
        select(Habit).where(Habit.user_id == partner_id, Habit.is_active == True)
        .order_by(Habit.streak_current.desc()).limit(1)
    )
    p_best = p_habits_r.scalars().first()

    return {
        "me":      me,
        "partner": partner,
        "me_streak":      (me_best.streak_current if me_best else 0,
                           me_best.action if me_best else "—"),
        "partner_streak": (p_best.streak_current if p_best else 0,
                           p_best.action if p_best else "—"),
    }