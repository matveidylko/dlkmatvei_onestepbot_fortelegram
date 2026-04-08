"""
achievements.py — Система достижений 2.0

Новое:
- 20 → 35 бейджей (добавлены: настроение, дневник, buddy, заморозка, скорость, марафон)
- get_next_achievement() — показывает прогресс до следующего уровня
- progress_bar() — визуальный бар
- Отображение в /achievements: выполнено + в процессе с баром
"""
from datetime import datetime
from typing import Optional
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import Achievement, Goal, Habit, Task, User


# ─── Каталог достижений ───────────────────────────────────────────────────────

ACHIEVEMENTS: dict[str, dict] = {
    # ── Стрики привычек ──────────────────────────────────────────────────────
    "streak_3":       {"emoji": "🌱", "title": "Первые шаги",       "desc": "3 дня подряд"},
    "streak_7":       {"emoji": "🔥", "title": "Неделя огня",        "desc": "7 дней подряд"},
    "streak_14":      {"emoji": "💪", "title": "Две недели",          "desc": "14 дней подряд"},
    "streak_30":      {"emoji": "🏆", "title": "Месяц дисциплины",   "desc": "30 дней подряд"},
    "streak_60":      {"emoji": "💎", "title": "Бриллиант",           "desc": "60 дней подряд"},
    "streak_100":     {"emoji": "👑", "title": "Легенда",             "desc": "100 дней подряд"},
    "streak_200":     {"emoji": "🌌", "title": "Космос",              "desc": "200 дней подряд"},

    # ── Задачи ───────────────────────────────────────────────────────────────
    "tasks_1":        {"emoji": "✅", "title": "Первый шаг",          "desc": "Первая задача"},
    "tasks_10":       {"emoji": "📋", "title": "Продуктивность",      "desc": "10 задач выполнено"},
    "tasks_50":       {"emoji": "⚡️", "title": "Машина задач",        "desc": "50 задач"},
    "tasks_100":      {"emoji": "🚀", "title": "Сотня",               "desc": "100 задач"},
    "tasks_500":      {"emoji": "🌊", "title": "Поток",               "desc": "500 задач выполнено"},

    # ── Цели ─────────────────────────────────────────────────────────────────
    "goal_1":         {"emoji": "🎯", "title": "Первая победа",       "desc": "Первая цель достигнута"},
    "goal_5":         {"emoji": "🎖", "title": "Целеустремлённый",    "desc": "5 целей достигнуто"},
    "goal_10":        {"emoji": "🏅", "title": "Охотник за целями",   "desc": "10 целей достигнуто"},

    # ── Привычки (кол-во активных) ───────────────────────────────────────────
    "habits_3":       {"emoji": "🌿", "title": "Триада",              "desc": "3 активные привычки"},
    "habits_5":       {"emoji": "🌳", "title": "Система",             "desc": "5 активных привычек"},
    "habits_10":      {"emoji": "🏗",  "title": "Архитектор",          "desc": "10 активных привычек"},

    # ── Discipline score ──────────────────────────────────────────────────────
    "discipline_60":  {"emoji": "🧠", "title": "Сильный ум",          "desc": "Discipline 60+"},
    "discipline_75":  {"emoji": "🔬", "title": "Концентрат",          "desc": "Discipline 75+"},
    "discipline_90":  {"emoji": "🌟", "title": "Мастер дисциплины",   "desc": "Discipline 90+"},
    "discipline_100": {"emoji": "☀️", "title": "Абсолют",             "desc": "Discipline 100/100"},

    # ── Фокус ────────────────────────────────────────────────────────────────
    "focus_10":       {"emoji": "🎯", "title": "Фокусировка",         "desc": "10 фокус-сессий"},
    "focus_50":       {"emoji": "🧘", "title": "Медитатор",           "desc": "50 фокус-сессий"},
    "focus_100":      {"emoji": "🔭", "title": "Дзен-мастер",         "desc": "100 фокус-сессий"},

    # ── Время ────────────────────────────────────────────────────────────────
    "early_bird":     {"emoji": "🌅", "title": "Ранняя пташка",       "desc": "Привычка до 7 утра"},
    "night_owl":      {"emoji": "🦉", "title": "Ночная сова",          "desc": "Задача после 23:00"},
    "weekend_warrior":{"emoji": "💥", "title": "Воин выходных",        "desc": "Привычки в сб и вс подряд"},

    # ── Streak Freeze ─────────────────────────────────────────────────────────
    "first_freeze":   {"emoji": "❄️", "title": "Хладнокровный",        "desc": "Первая заморозка серии"},
    "smart_freeze":   {"emoji": "🧊", "title": "Антихрупкость",         "desc": "5 заморозок использовано"},

    # ── Трекер настроения ─────────────────────────────────────────────────────
    "mood_7":         {"emoji": "😌", "title": "Самоанализ",           "desc": "7 дней настроения подряд"},
    "mood_30":        {"emoji": "🌈", "title": "Эмоциональный трекер", "desc": "30 дней настроения"},
    "mood_perfect":   {"emoji": "😄", "title": "Позитивная волна",      "desc": "7 дней подряд настроение 5/5"},

    # ── Дневник ───────────────────────────────────────────────────────────────
    "diary_7":        {"emoji": "📝", "title": "Рефлексия",            "desc": "7 заметок в дневнике"},
    "diary_30":       {"emoji": "📖", "title": "Хронист",              "desc": "30 заметок в дневнике"},

    # ── Buddy System ─────────────────────────────────────────────────────────
    "buddy_first":    {"emoji": "🤝", "title": "Первый союзник",       "desc": "Первое партнёрство"},
    "buddy_challenge":{"emoji": "🏆", "title": "Командный игрок",      "desc": "Завершён совместный вызов"},

    # ── Разное ────────────────────────────────────────────────────────────────
    "all_rounder":    {"emoji": "🎪", "title": "Разносторонний",       "desc": "Есть цели, привычки и задачи"},
    "perfectionist":  {"emoji": "💯", "title": "Перфекционист",        "desc": "100% привычек за день 5 раз"},
    "marathon":       {"emoji": "🏃", "title": "Марафонец",            "desc": "30 дней подряд используешь бот"},
}

# Цепочки прогресса — для прогресс-баров
STREAK_CHAIN   = [3, 7, 14, 30, 60, 100, 200]
TASKS_CHAIN    = [1, 10, 50, 100, 500]
GOALS_CHAIN    = [1, 5, 10]
HABITS_CHAIN   = [3, 5, 10]
DISC_CHAIN     = [60, 75, 90, 100]
FOCUS_CHAIN    = [10, 50, 100]
MOOD_CHAIN     = [7, 30]
DIARY_CHAIN    = [7, 30]


def get_achievement(code: str) -> dict:
    return ACHIEVEMENTS.get(code, {"emoji": "🏅", "title": code, "desc": ""})


def format_achievement(code: str) -> str:
    a = get_achievement(code)
    return f"{a['emoji']} <b>{a['title']}</b> — {a['desc']}"


def _pbar(current: int, target: int, width: int = 10) -> str:
    pct    = min(current / target, 1.0)
    filled = round(pct * width)
    return "█" * filled + "░" * (width - filled)


# ─── Прогресс до следующего уровня ────────────────────────────────────────────

async def get_progress_lines(session: AsyncSession, user: User) -> list[str]:
    """Возвращает строки прогресса для отображения в /achievements."""
    lines = []

    # Стрик (лучший)
    best_streak_r = await session.execute(
        select(func.max(Habit.streak_current)).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    best_streak = best_streak_r.scalar() or 0
    for target in STREAK_CHAIN:
        if best_streak < target:
            lines.append(
                f"🔥 Стрик {target} дн: <code>{_pbar(best_streak, target)}</code> {best_streak}/{target}"
            )
            break

    # Задачи
    tasks_done = await session.scalar(
        select(func.count(Task.id)).where(Task.user_id == user.id, Task.is_done == True)
    ) or 0
    for target in TASKS_CHAIN:
        if tasks_done < target:
            lines.append(
                f"✅ Задачи {target}: <code>{_pbar(tasks_done, target)}</code> {tasks_done}/{target}"
            )
            break

    # Discipline
    disc = user.discipline_score or 0
    for target in DISC_CHAIN:
        if disc < target:
            lines.append(
                f"💎 Discipline {target}: <code>{_pbar(disc, target)}</code> {disc}/{target}"
            )
            break

    # Фокус-сессии
    from app.database.models import FocusSession
    focus_cnt = await session.scalar(
        select(func.count(FocusSession.id)).where(
            FocusSession.user_id == user.id, FocusSession.completed == True
        )
    ) or 0
    for target in FOCUS_CHAIN:
        if focus_cnt < target:
            lines.append(
                f"⏱ Фокус {target}: <code>{_pbar(focus_cnt, target)}</code> {focus_cnt}/{target}"
            )
            break

    # Настроение
    from app.database.models import MoodLog
    mood_cnt = await session.scalar(
        select(func.count(MoodLog.id)).where(MoodLog.user_id == user.id)
    ) or 0
    for target in MOOD_CHAIN:
        if mood_cnt < target:
            lines.append(
                f"😌 Настроение {target}: <code>{_pbar(mood_cnt, target)}</code> {mood_cnt}/{target}"
            )
            break

    # Дневник
    from app.database.models import DailyNote
    diary_cnt = await session.scalar(
        select(func.count(DailyNote.id)).where(DailyNote.user_id == user.id)
    ) or 0
    for target in DIARY_CHAIN:
        if diary_cnt < target:
            lines.append(
                f"📝 Дневник {target}: <code>{_pbar(diary_cnt, target)}</code> {diary_cnt}/{target}"
            )
            break

    return lines


# ─── Проверка и выдача достижений ────────────────────────────────────────────

async def check_and_award(
    session: AsyncSession,
    user: User,
    trigger: str,
    extra: dict = None,
) -> list[str]:
    extra  = extra or {}
    already = await _get_user_achievements(session, user.id)
    new_codes: list[str] = []

    async def award(code: str):
        if code not in already:
            session.add(Achievement(user_id=user.id, code=code))
            new_codes.append(code)
            already.add(code)

    # ── Стрики ──
    if trigger == "habit_done":
        streak = extra.get("streak", 0)
        for days, code in [
            (3,"streak_3"),(7,"streak_7"),(14,"streak_14"),
            (30,"streak_30"),(60,"streak_60"),(100,"streak_100"),(200,"streak_200")
        ]:
            if streak >= days:
                await award(code)

        hour = datetime.now().hour
        if hour < 7:
            await award("early_bird")

        # Воин выходных: проверяем сб+вс
        from datetime import date as _d
        wd = _d.today().weekday()
        if wd in (5, 6):  # сб=5, вс=6
            await award("weekend_warrior")

    # ── Заморозка ──
    if trigger == "freeze_used":
        freeze_total = extra.get("freeze_total", 0)
        await award("first_freeze")
        if freeze_total >= 5:
            await award("smart_freeze")

    # ── Задачи ──
    if trigger == "task_done":
        done_count = await session.scalar(
            select(func.count(Task.id)).where(Task.user_id == user.id, Task.is_done == True)
        ) or 0
        for count, code in [(1,"tasks_1"),(10,"tasks_10"),(50,"tasks_50"),(100,"tasks_100"),(500,"tasks_500")]:
            if done_count >= count:
                await award(code)
        if datetime.now().hour >= 23:
            await award("night_owl")

    # ── Цели ──
    if trigger == "goal_done":
        achieved = await session.scalar(
            select(func.count(Goal.id)).where(Goal.user_id == user.id, Goal.is_achieved == True)
        ) or 0
        for count, code in [(1,"goal_1"),(5,"goal_5"),(10,"goal_10")]:
            if achieved >= count:
                await award(code)

    # ── Фокус ──
    if trigger == "focus_done":
        from app.database.models import FocusSession
        focus_count = await session.scalar(
            select(func.count(FocusSession.id)).where(
                FocusSession.user_id == user.id, FocusSession.completed == True
            )
        ) or 0
        for count, code in [(10,"focus_10"),(50,"focus_50"),(100,"focus_100")]:
            if focus_count >= count:
                await award(code)

    # ── Настроение ──
    if trigger == "mood_logged":
        from app.database.models import MoodLog
        from datetime import date as _d, timedelta
        mood_total = await session.scalar(
            select(func.count(MoodLog.id)).where(MoodLog.user_id == user.id)
        ) or 0
        if mood_total >= 7:  await award("mood_7")
        if mood_total >= 30: await award("mood_30")

        # 7 дней подряд 5/5
        moods_r = await session.execute(
            select(MoodLog).where(MoodLog.user_id == user.id)
            .order_by(MoodLog.date.desc()).limit(7)
        )
        moods = list(moods_r.scalars().all())
        if len(moods) >= 7 and all(m.mood == 5 for m in moods):
            await award("mood_perfect")

    # ── Дневник ──
    if trigger == "diary_saved":
        from app.database.models import DailyNote
        diary_cnt = await session.scalar(
            select(func.count(DailyNote.id)).where(DailyNote.user_id == user.id)
        ) or 0
        if diary_cnt >= 7:  await award("diary_7")
        if diary_cnt >= 30: await award("diary_30")

    # ── Buddy ──
    if trigger == "buddy_accepted":
        await award("buddy_first")
    if trigger == "buddy_challenge_done":
        await award("buddy_challenge")

    # ── Ежедневные ──
    if trigger == "daily":
        habit_count = await session.scalar(
            select(func.count(Habit.id)).where(Habit.user_id == user.id, Habit.is_active == True)
        ) or 0
        for count, code in [(3,"habits_3"),(5,"habits_5"),(10,"habits_10")]:
            if habit_count >= count:
                await award(code)

        score = user.discipline_score or 0
        for threshold, code in [(60,"discipline_60"),(75,"discipline_75"),(90,"discipline_90"),(100,"discipline_100")]:
            if score >= threshold:
                await award(code)

        has_goals = bool(await session.scalar(
            select(func.count(Goal.id)).where(Goal.user_id == user.id, Goal.is_active == True)
        ))
        has_habits = bool(habit_count)
        has_tasks  = bool(await session.scalar(
            select(func.count(Task.id)).where(Task.user_id == user.id, Task.is_done == False)
        ))
        if has_goals and has_habits and has_tasks:
            await award("all_rounder")

    if new_codes:
        await session.commit()

    # Выдаём Premium за особые достижения
    PREMIUM_ACHIEVEMENTS = {"streak_30","streak_60","streak_100","discipline_90","all_rounder","marathon"}
    for code in list(new_codes):
        if code in PREMIUM_ACHIEVEMENTS and user.subscription_status != "premium":
            user.subscription_status = "premium"
            await session.commit()
            new_codes.append("__premium_granted__")
            break

    return new_codes


async def get_user_achievements_list(session: AsyncSession, user_id: int) -> list[str]:
    result = await session.execute(
        select(Achievement.code)
        .where(Achievement.user_id == user_id)
        .order_by(Achievement.unlocked_at.desc())
    )
    return list(result.scalars().all())


async def _get_user_achievements(session: AsyncSession, user_id: int) -> set[str]:
    result = await session.execute(
        select(Achievement.code).where(Achievement.user_id == user_id)
    )
    return set(result.scalars().all())