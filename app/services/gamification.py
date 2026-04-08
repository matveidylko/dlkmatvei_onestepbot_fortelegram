"""
gamification.py — XP, уровни, лиги, сезонные челленджи

XP начисляется за:
- Выполнение привычки: +10 XP (×2 если стрик 7+, ×3 если стрик 30+)
- Выполнение задачи:   +5 XP (высокий приоритет: +10)
- Завершение цели:     +50 XP
- Фокус-сессия:        +1 XP за каждые 5 минут
- Ежедневный 100%:     +25 XP
- Оценка настроения:   +3 XP
- Заметка дня:         +5 XP

Уровни (каждые 100 XP → новый уровень, потом квадратичный рост):
1-5: Новичок, 6-10: Практик, 11-20: Мастер, 21-50: Эксперт, 51+: Легенда

Лиги (сброс каждый сезон / квартал):
bronze → silver → gold → diamond → legend
"""
import math
from datetime import date as date_type, timedelta
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    User, DailyStats, Habit, HabitLog, SeasonChallenge
)

# ─── Константы ───────────────────────────────────────────────────────────────

XP_HABIT_BASE    = 10
XP_TASK_BASE     = 5
XP_TASK_HIGH     = 10
XP_GOAL_DONE     = 50
XP_FOCUS_PER_5M  = 1
XP_DAILY_100     = 25
XP_MOOD          = 3
XP_JOURNAL       = 5
XP_STREAK_BONUS  = {7: 2, 30: 3}   # множитель

LEVELS = {
    range(1, 6):    "🌱 Новичок",
    range(6, 11):   "⚡️ Практик",
    range(11, 21):  "🔥 Мастер",
    range(21, 51):  "💎 Эксперт",
    range(51, 999): "👑 Легенда",
}

LEAGUES = ["bronze", "silver", "gold", "diamond", "legend"]
LEAGUE_LABELS = {
    "bronze":  "🥉 Бронза",
    "silver":  "🥈 Серебро",
    "gold":    "🥇 Золото",
    "diamond": "💎 Алмаз",
    "legend":  "👑 Легенда",
}
LEAGUE_ICONS = {
    "bronze": "🥉", "silver": "🥈", "gold": "🥇",
    "diamond": "💎", "legend": "👑",
}

# XP для повышения лиги (season_xp порог)
LEAGUE_THRESHOLDS = {
    "bronze": 0, "silver": 300, "gold": 800,
    "diamond": 1800, "legend": 4000,
}

# ─── Сезонные челленджи ──────────────────────────────────────────────────────

SEASON_TEMPLATES = [
    {
        "id": "streak_21",
        "title": "🔥 Несломимый",
        "desc": "Выполняй любую привычку 21 день подряд",
        "target": 21,
        "metric": "streak",
        "xp": 200,
    },
    {
        "id": "tasks_50",
        "title": "✅ Машина дел",
        "desc": "Выполни 50 задач за сезон",
        "target": 50,
        "metric": "tasks",
        "xp": 150,
    },
    {
        "id": "focus_300",
        "title": "⏱ Мастер фокуса",
        "desc": "Набери 300 минут фокус-сессий",
        "target": 300,
        "metric": "focus",
        "xp": 180,
    },
    {
        "id": "perfect_week",
        "title": "🌟 Идеальная неделя",
        "desc": "7 дней подряд выполни все привычки на 100%",
        "target": 7,
        "metric": "perfect_days",
        "xp": 250,
    },
    {
        "id": "mood_14",
        "title": "😄 Позитивная волна",
        "desc": "Отмечай настроение 14 дней подряд",
        "target": 14,
        "metric": "mood_streak",
        "xp": 100,
    },
]


# ─── Расчёт уровня из XP ─────────────────────────────────────────────────────

def xp_for_level(level: int) -> int:
    """XP необходимый для достижения данного уровня."""
    if level <= 10:
        return level * 100
    return 1000 + (level - 10) ** 2 * 50


def level_from_xp(total_xp: int) -> int:
    level = 1
    while xp_for_level(level + 1) <= total_xp:
        level += 1
    return level


def xp_progress(total_xp: int) -> tuple[int, int, int]:
    """Возвращает (level, xp_in_level, xp_to_next)."""
    level = level_from_xp(total_xp)
    prev  = xp_for_level(level)
    nxt   = xp_for_level(level + 1)
    return level, total_xp - prev, nxt - prev


def get_level_title(level: int) -> str:
    for rng, title in LEVELS.items():
        if level in rng:
            return title
    return "👑 Легенда"


def league_for_season_xp(season_xp: int) -> str:
    league = "bronze"
    for name, threshold in LEAGUE_THRESHOLDS.items():
        if season_xp >= threshold:
            league = name
    return league


# ─── Начисление XP ───────────────────────────────────────────────────────────

async def award_xp(
    session: AsyncSession,
    user: User,
    amount: int,
    reason: str = "",
) -> tuple[int, bool, bool]:
    """
    Начисляет XP пользователю.
    Возвращает (new_total_xp, level_up: bool, league_up: bool).
    """
    old_level  = level_from_xp(user.xp)
    old_league = user.league

    user.xp        = (user.xp or 0) + amount
    user.season_xp = (user.season_xp or 0) + amount

    new_level  = level_from_xp(user.xp)
    new_league = league_for_season_xp(user.season_xp)

    level_up  = new_level > old_level
    league_up = LEAGUES.index(new_league) > LEAGUES.index(old_league)

    if level_up:
        user.level = new_level
    if league_up:
        user.league = new_league

    await session.commit()
    return user.xp, level_up, league_up


async def award_habit_xp(session: AsyncSession, user: User, streak: int) -> tuple[int, bool, bool]:
    mult = 1
    for threshold, m in sorted(XP_STREAK_BONUS.items(), reverse=True):
        if streak >= threshold:
            mult = m
            break
    return await award_xp(session, user, XP_HABIT_BASE * mult, f"habit streak={streak}")


async def award_task_xp(session: AsyncSession, user: User, priority: int = 2) -> tuple[int, bool, bool]:
    xp = XP_TASK_HIGH if priority == 1 else XP_TASK_BASE
    return await award_xp(session, user, xp, f"task priority={priority}")


async def award_focus_xp(session: AsyncSession, user: User, minutes: int) -> tuple[int, bool, bool]:
    xp = (minutes // 5) * XP_FOCUS_PER_5M
    if xp <= 0:
        return user.xp, False, False
    return await award_xp(session, user, xp, f"focus {minutes}m")


# ─── Сезонные челленджи ──────────────────────────────────────────────────────

def current_season() -> str:
    d = date_type.today()
    q = (d.month - 1) // 3 + 1
    return f"{d.year}_Q{q}"


async def get_or_create_season_challenges(
    session: AsyncSession, user: User
) -> list[SeasonChallenge]:
    """Возвращает активные челленджи сезона, создаёт если нет."""
    season = current_season()
    existing_r = await session.execute(
        select(SeasonChallenge).where(
            SeasonChallenge.user_id == user.id,
            SeasonChallenge.season  == season,
        )
    )
    existing = list(existing_r.scalars().all())
    if existing:
        return existing

    # Создаём 3 случайных из шаблонов (детерминированно по user_id)
    import hashlib
    seed = int(hashlib.md5(f"{user.id}{season}".encode()).hexdigest(), 16)
    templates = SEASON_TEMPLATES.copy()
    # shuffle deterministically
    for i in range(len(templates) - 1, 0, -1):
        j = seed % (i + 1)
        templates[i], templates[j] = templates[j], templates[i]
        seed //= (i + 1)
    selected = templates[:3]

    from datetime import date as _d
    today = _d.today()
    season_end = _d(today.year, ((today.month - 1) // 3) * 3 + 3, 28)

    challenges = []
    for t in selected:
        ch = SeasonChallenge(
            user_id=user.id, season=season,
            template_id=t["id"], title=t["title"],
            target=t["target"], current=0,
            xp_reward=t["xp"], deadline=season_end,
        )
        session.add(ch)
        challenges.append(ch)
    await session.commit()
    return challenges


async def update_season_progress(
    session: AsyncSession, user: User, metric: str, value: int = 1
) -> list[SeasonChallenge]:
    """Обновляет прогресс сезонных челленджей. Возвращает список завершённых."""
    season = current_season()
    chs_r = await session.execute(
        select(SeasonChallenge).where(
            SeasonChallenge.user_id == user.id,
            SeasonChallenge.season  == season,
            SeasonChallenge.is_done == False,
        )
    )
    challenges = list(chs_r.scalars().all())
    completed = []
    for t in SEASON_TEMPLATES:
        if t["metric"] != metric:
            continue
        for ch in challenges:
            if ch.template_id == t["id"]:
                ch.current = min(ch.current + value, ch.target)
                if ch.current >= ch.target:
                    ch.is_done = True
                    completed.append(ch)
                    await award_xp(session, user, ch.xp_reward, f"season:{ch.template_id}")
    if completed:
        await session.commit()
    return completed


# ─── Лидерборд ───────────────────────────────────────────────────────────────

async def get_league_leaderboard(
    session: AsyncSession, league: str, limit: int = 10
) -> list[dict]:
    """Топ пользователей лиги по season_xp."""
    users_r = await session.execute(
        select(User)
        .where(User.league == league)
        .order_by(User.season_xp.desc())
        .limit(limit)
    )
    users = list(users_r.scalars().all())
    return [
        {
            "name":      u.name or u.username or "???",
            "xp":        u.season_xp,
            "level":     u.level,
            "discipline": u.discipline_score,
        }
        for u in users
    ]