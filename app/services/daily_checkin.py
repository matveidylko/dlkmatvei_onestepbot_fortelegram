"""
daily_checkin.py — Вечерний итог дня 2.0

Собирает полную картину дня и формирует:
- Текстовый блок со статистикой
- Мини-график настроения за 7 дней (ASCII в сообщении)
- Умный ИИ-инсайт конкретно о сегодняшнем дне
- Вопрос рефлексии (чтобы написать заметку)
"""
import httpx
from datetime import date as date_type, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import (
    DailyStats, Habit, HabitLog, MoodLog, DailyNote, Task, FocusSession, User
)


MOOD_CHARS  = {1: "▁", 2: "▃", 3: "▅", 4: "▇", 5: "█"}
MOOD_EMOJIS = {1: "😞", 2: "😕", 3: "😐", 4: "🙂", 5: "😄"}
DAYS_SHORT  = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]


async def build_daily_checkin(
    session: AsyncSession,
    user: User,
    groq_api_key: str | None = None,
) -> tuple[str, bool]:
    """
    Возвращает (текст итога дня, есть_ли_заметка_уже).
    """
    today    = date_type.today()
    today_wd = {0:"mon",1:"tue",2:"wed",3:"thu",4:"fri",5:"sat",6:"sun"}[today.weekday()]

    # ── Статистика сегодня ────────────────────────────────────────────────────
    stats_r = await session.execute(
        select(DailyStats).where(DailyStats.user_id == user.id, DailyStats.date == today)
    )
    stats  = stats_r.scalar_one_or_none()
    done_h = stats.completed_habits if stats else 0
    skip_h = stats.skipped_habits   if stats else 0
    done_t = stats.completed_tasks  if stats else 0
    focus_m = stats.focus_minutes   if stats else 0

    # ── Привычки подробно ────────────────────────────────────────────────────
    habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    all_habits = list(habits_r.scalars().all())
    today_habits = [
        h for h in all_habits
        if not h.repeat_days or today_wd in h.repeat_days.split(",")
    ]
    done_ids: set[int] = set()
    if today_habits:
        logs_r = await session.execute(
            select(HabitLog.habit_id).where(
                HabitLog.habit_id.in_([h.id for h in today_habits]),
                HabitLog.date == today, HabitLog.completed == True
            )
        )
        done_ids = set(logs_r.scalars().all())

    total_h = len(today_habits)
    pct_h   = round(done_h / total_h * 100) if total_h > 0 else 0
    bar_h   = "█" * round(pct_h / 10) + "░" * (10 - round(pct_h / 10))

    # ── Настроение сегодня ───────────────────────────────────────────────────
    mood_r = await session.execute(
        select(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date == today)
    )
    mood_today = mood_r.scalar_one_or_none()

    # ── Настроение за 7 дней — мини-график ──────────────────────────────────
    week_moods = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        m_r = await session.execute(
            select(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date == d)
        )
        m = m_r.scalar_one_or_none()
        week_moods.append((d, m.mood if m else None))

    mood_graph = ""
    if any(v for _, v in week_moods):
        chars = ""
        labels = ""
        for d, v in week_moods:
            chars  += MOOD_CHARS.get(v, "·") + " "
            labels += DAYS_SHORT[d.weekday()] + " "
        mood_graph = f"\n😌 Настроение: <code>{chars.strip()}</code>\n<code>{labels.strip()}</code>"

    # ── Заметка дня ──────────────────────────────────────────────────────────
    note_r = await session.execute(
        select(DailyNote).where(DailyNote.user_id == user.id, DailyNote.date == today)
    )
    note     = note_r.scalar_one_or_none()
    has_note = note is not None

    # ── Лучший стрик дня ─────────────────────────────────────────────────────
    best_streak = max((h.streak_current or 0 for h in today_habits), default=0)
    streak_line = ""
    if best_streak >= 7:
        streak_line = f"\n🔥 Лучший стрик сегодня: <b>{best_streak} дней</b>"

    # ── Вердикт ──────────────────────────────────────────────────────────────
    if pct_h >= 90:   verdict_emoji, verdict = "🌟", "Отличный день!"
    elif pct_h >= 70: verdict_emoji, verdict = "💪", "Хорошо!"
    elif pct_h >= 50: verdict_emoji, verdict = "🙂", "Неплохо."
    elif total_h == 0: verdict_emoji, verdict = "📭", "Тихий день."
    else:              verdict_emoji, verdict = "⚡️", "Завтра лучше!"

    # ── ИИ-инсайт ────────────────────────────────────────────────────────────
    ai_insight = ""
    if groq_api_key:
        try:
            ai_insight = await _get_evening_insight(
                user, done_h, total_h, done_t, focus_m,
                mood_today.mood if mood_today else None,
                groq_api_key
            )
        except Exception:
            pass

    # ── Формируем текст ───────────────────────────────────────────────────────
    name = user.name or ""
    lines = [f"{verdict_emoji} <b>Итог дня{', ' + name if name else ''}</b>  {today.strftime('%d.%m')}\n"]

    # Привычки
    lines.append(f"🔥 Привычки: <b>{done_h}/{total_h}</b>")
    lines.append(f"<code>{bar_h}</code>  {pct_h}%")

    # Детали невыполненных (до 3)
    missed = [h for h in today_habits if h.id not in done_ids][:3]
    if missed:
        missed_str = ", ".join(f"«{h.action}»" for h in missed)
        lines.append(f"<i>Не выполнено: {missed_str}</i>")

    lines.append("")

    # Задачи и фокус
    if done_t > 0 or focus_m > 0:
        parts = []
        if done_t  > 0: parts.append(f"✅ Задач: <b>{done_t}</b>")
        if focus_m > 0: parts.append(f"⏱ Фокус: <b>{focus_m} мин</b>")
        lines.append("  ".join(parts))

    # Стрик
    if streak_line:
        lines.append(streak_line)

    # Настроение + график
    if mood_today:
        lines.append(f"\n{MOOD_EMOJIS[mood_today.mood]} Настроение: {mood_today.mood}/5")
    if mood_graph:
        lines.append(mood_graph)

    # ИИ-инсайт
    if ai_insight:
        lines.append(f"\n💬 <i>{ai_insight}</i>")

    # Заметка
    if note:
        short = note.text[:80] + ("…" if len(note.text) > 80 else "")
        lines.append(f"\n📝 <i>{short}</i>")

    lines.append(f"\n{verdict}")

    return "\n".join(lines), has_note


async def _get_evening_insight(
    user: User,
    done_h: int, total_h: int, done_t: int,
    focus_m: int, mood: int | None,
    api_key: str
) -> str:
    """Короткий ИИ-инсайт конкретно о сегодняшнем дне."""
    from app.services.ai_service import STYLE_DESCRIPTION
    pct  = round(done_h / total_h * 100) if total_h > 0 else 0
    style = STYLE_DESCRIPTION.get(user.style, "нейтральный")
    mood_str = f", настроение {mood}/5" if mood else ""

    prompt = (
        f"Дай один КОНКРЕТНЫЙ инсайт по итогу дня — 1-2 предложения.\n"
        f"Данные: {done_h}/{total_h} привычек ({pct}%), {done_t} задач, "
        f"{focus_m} мин фокуса{mood_str}.\n"
        f"Имя: {user.name or 'друг'}. Стиль: {style}.\n"
        f"Инсайт должен быть конкретным: либо похвала с акцентом на цифру, "
        f"либо наблюдение о паттерне, либо один совет на завтра.\n"
        f"Без вступлений. Только текст инсайта."
    )

    async with httpx.AsyncClient(timeout=8) as client:
        r = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 100, "temperature": 0.7
            }
        )
        return r.json()["choices"][0]["message"]["content"].strip()