"""
dna_service.py — ДНК продуктивности

Анализирует 30 дней данных и выдаёт:
- Архетип: Жаворонок / Сова / Спринтер / Марафонец / Хаотик
- Пиковые часы активности
- Лучший день недели
- Корреляция настроения и продуктивности
- Персональный инсайт от ИИ
"""
from collections import Counter, defaultdict
from datetime import date as date_type, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database.models import DailyStats, HabitLog, Habit, MoodLog, User

ARCHETYPES = {
    "lark": {
        "name":  "🌅 Жаворонок",
        "desc":  "Ты продуктивнее всего в первой половине дня. Утро — твоё золотое время.",
        "tip":   "Ставь самые важные привычки на 7-10 утра. Вечером только лёгкие задачи.",
        "emoji": "🌅",
    },
    "owl": {
        "name":  "🦉 Сова",
        "desc":  "Ты разгоняешься к вечеру. Пик концентрации — после 20:00.",
        "tip":   "Не насилуй себя ранними подъёмами. Планируй важное на вечер.",
        "emoji": "🦉",
    },
    "sprinter": {
        "name":  "⚡️ Спринтер",
        "desc":  "Взрывные периоды активности сменяются восстановлением. Ты работаешь циклами.",
        "tip":   "Используй технику Помодоро. Планируй «спринт-недели» с отдыхом между ними.",
        "emoji": "⚡️",
    },
    "marathon": {
        "name":  "🏃 Марафонец",
        "desc":  "Стабильность — твоя суперсила. Ты редко сгораешь, но и редко даёшь пики.",
        "tip":   "Постепенно увеличивай нагрузку — +1 привычка каждые 2 недели.",
        "emoji": "🏃",
    },
    "chaotic": {
        "name":  "🌪 Хаотик",
        "desc":  "Нестабильный ритм. Сильные дни чередуются с пропусками без паттерна.",
        "tip":   "Начни с одной якорной привычки и держи её любой ценой.",
        "emoji": "🌪",
    },
}

DAYS_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


async def compute_dna(session: AsyncSession, user: User) -> dict:
    """
    Вычисляет ДНК продуктивности по данным за 30 дней.
    Возвращает словарь с архетипом, пиковыми часами и инсайтами.
    """
    today   = date_type.today()
    d30     = today - timedelta(days=29)

    # ── Статистика по дням ───────────────────────────────────
    stats_r = await session.execute(
        select(DailyStats).where(
            DailyStats.user_id == user.id,
            DailyStats.date    >= d30,
        ).order_by(DailyStats.date)
    )
    stats = list(stats_r.scalars())

    # ── Логи привычек с временем ─────────────────────────────
    habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    habits = list(habits_r.scalars())

    # Собираем время напоминаний как прокси часа активности
    hour_counts: Counter = Counter()
    for h in habits:
        if h.remind_at:
            try:
                hour = int(h.remind_at.split(":")[0])
                # Если привычка выполнялась — считаем этот час активным
                logs_r = await session.execute(
                    select(HabitLog).where(
                        HabitLog.habit_id  == h.id,
                        HabitLog.date      >= d30,
                        HabitLog.completed == True,
                    )
                )
                count = len(list(logs_r.scalars()))
                hour_counts[hour] += count
            except (ValueError, IndexError):
                pass

    # ── Настроение ───────────────────────────────────────────
    moods_r = await session.execute(
        select(MoodLog).where(
            MoodLog.user_id == user.id,
            MoodLog.date    >= d30,
        )
    )
    moods = list(moods_r.scalars())
    avg_mood = round(sum(m.mood for m in moods) / len(moods), 1) if moods else None

    # ── Лучшие/худшие дни недели ─────────────────────────────
    day_scores: dict[int, list] = defaultdict(list)
    for s in stats:
        total = (s.completed_habits or 0) + (s.completed_tasks or 0)
        day_scores[s.date.weekday()].append(total)

    day_avg = {
        d: round(sum(v) / len(v), 1)
        for d, v in day_scores.items() if v
    }
    best_day  = max(day_avg, key=day_avg.get) if day_avg else None
    worst_day = min(day_avg, key=day_avg.get) if day_avg else None

    # ── Пиковые часы ─────────────────────────────────────────
    peak_hours = [h for h, _ in hour_counts.most_common(3)]
    morning_xp = sum(hour_counts.get(h, 0) for h in range(5, 13))
    evening_xp = sum(hour_counts.get(h, 0) for h in range(17, 24))

    # ── Стабильность (для архетипа) ──────────────────────────
    done_days  = [s for s in stats if (s.completed_habits or 0) > 0]
    total_days = len(stats)
    stability  = len(done_days) / total_days if total_days > 0 else 0

    # Разброс — стандартное отклонение продуктивности
    scores = [(s.completed_habits or 0) + (s.completed_tasks or 0) for s in stats]
    if scores:
        mean = sum(scores) / len(scores)
        variance = sum((x - mean) ** 2 for x in scores) / len(scores)
        std_dev = variance ** 0.5
    else:
        mean, std_dev = 0, 0

    # ── Определяем архетип ───────────────────────────────────
    archetype = _determine_archetype(
        morning_xp=morning_xp,
        evening_xp=evening_xp,
        stability=stability,
        std_dev=std_dev,
        mean=mean,
    )

    # Корреляция настроения и продуктивности
    mood_correlation = None
    if moods and stats:
        mood_map  = {m.date: m.mood for m in moods}
        pairs = []
        for s in stats:
            if s.date in mood_map:
                prod = (s.completed_habits or 0) + (s.completed_tasks or 0)
                pairs.append((mood_map[s.date], prod))
        if len(pairs) >= 5:
            avg_m = sum(p[0] for p in pairs) / len(pairs)
            avg_p = sum(p[1] for p in pairs) / len(pairs)
            num   = sum((p[0]-avg_m)*(p[1]-avg_p) for p in pairs)
            den_m = (sum((p[0]-avg_m)**2 for p in pairs))**0.5
            den_p = (sum((p[1]-avg_p)**2 for p in pairs))**0.5
            if den_m * den_p > 0:
                mood_correlation = round(num / (den_m * den_p), 2)

    return {
        "archetype":        archetype,
        "archetype_info":   ARCHETYPES[archetype],
        "peak_hours":       peak_hours,
        "best_day":         DAYS_RU[best_day] if best_day is not None else None,
        "worst_day":        DAYS_RU[worst_day] if worst_day is not None else None,
        "stability_pct":    round(stability * 100),
        "avg_mood":         avg_mood,
        "mood_correlation": mood_correlation,
        "total_days":       total_days,
        "morning_person":   morning_xp > evening_xp,
    }


def _determine_archetype(
    morning_xp: int, evening_xp: int,
    stability: float, std_dev: float, mean: float
) -> str:
    if stability < 0.4:
        return "chaotic"
    if std_dev > mean * 0.8 and stability > 0.5:
        return "sprinter"
    if stability > 0.75 and std_dev < mean * 0.4:
        return "marathon"
    if morning_xp > evening_xp * 1.5:
        return "lark"
    if evening_xp > morning_xp * 1.5:
        return "owl"
    return "marathon"


def format_dna_card(dna: dict) -> str:
    """Форматирует ДНК в красивый текст для отправки."""
    info  = dna["archetype_info"]
    peaks = ", ".join(f"{h}:00" for h in dna["peak_hours"]) if dna["peak_hours"] else "нет данных"

    lines = [
        f"🧬 <b>ДНК продуктивности</b>\n",
        f"{info['emoji']} <b>{info['name']}</b>\n",
        f"<i>{info['desc']}</i>\n",
    ]

    lines.append("📊 <b>Твои данные (30 дней):</b>")
    lines.append(f"⏰ Пик активности: <b>{peaks}</b>")

    if dna["best_day"]:
        lines.append(f"💪 Лучший день: <b>{dna['best_day']}</b>")
    if dna["worst_day"] and dna["worst_day"] != dna["best_day"]:
        lines.append(f"😴 Слабый день: <b>{dna['worst_day']}</b>")

    lines.append(f"🎯 Стабильность: <b>{dna['stability_pct']}%</b>")

    if dna["avg_mood"]:
        lines.append(f"😊 Среднее настроение: <b>{dna['avg_mood']}/5</b>")

    if dna["mood_correlation"] is not None:
        corr = dna["mood_correlation"]
        if corr > 0.4:
            corr_text = "📈 Хорошее настроение → больше делаешь"
        elif corr < -0.4:
            corr_text = "🔄 Продуктивность не зависит от настроения"
        else:
            corr_text = "↔️ Слабая связь настроения и дел"
        lines.append(f"🔗 {corr_text}")

    lines.append(f"\n💡 <b>Совет:</b> {info['tip']}")
    return "\n".join(lines)