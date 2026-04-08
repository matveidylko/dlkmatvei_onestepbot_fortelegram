"""
coach_service.py — ИИ-коуч: персональный план развития

Каждое воскресенье (или по запросу) генерирует:
1. Анализ прошлой недели (сильные стороны + слабые)
2. Фокус на следующую неделю (одна главная область)
3. 3-5 конкретных рекомендаций с привязкой к целям/привычкам
4. Мотивационное послание в стиле пользователя
"""
import json
import httpx
from datetime import date as date_type, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    User, Goal, Habit, HabitLog, DailyStats,
    Task, MoodLog, FocusSession, CoachPlan
)
from app.services.ai_service import STYLE_DESCRIPTION


async def get_or_generate_coach_plan(
    session: AsyncSession,
    user: User,
    groq_api_key: str,
    force: bool = False,
) -> CoachPlan:
    """
    Возвращает план на текущую неделю.
    Если плана нет или force=True — генерирует новый через ИИ.
    """
    today      = date_type.today()
    week_start = today - timedelta(days=today.weekday())  # понедельник

    if not force:
        existing_r = await session.execute(
            select(CoachPlan).where(
                CoachPlan.user_id   == user.id,
                CoachPlan.week_start == week_start,
                CoachPlan.is_active  == True,
            )
        )
        existing = existing_r.scalar_one_or_none()
        if existing:
            return existing

    # Собираем данные о пользователе
    context = await _gather_context(session, user)

    # Генерируем план через Groq
    plan_text, focus_area = await _generate_plan(user, context, groq_api_key)

    # Деактивируем старый план
    await session.execute(
        __import__('sqlalchemy', fromlist=['update']).update(CoachPlan)
        .where(CoachPlan.user_id == user.id, CoachPlan.is_active == True)
        .values(is_active=False)
    )

    plan = CoachPlan(
        user_id=user.id,
        week_start=week_start,
        plan_text=plan_text,
        focus_area=focus_area,
        is_active=True,
    )
    session.add(plan)
    await session.commit()
    return plan


async def _gather_context(session: AsyncSession, user: User) -> dict:
    today      = date_type.today()
    week_ago   = today - timedelta(days=7)
    month_ago  = today - timedelta(days=30)

    # Привычки
    habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    habits = list(habits_r.scalars().all())

    # Статистика за неделю
    stats_r = await session.execute(
        select(DailyStats).where(
            DailyStats.user_id == user.id,
            DailyStats.date    >= week_ago,
        )
    )
    stats_list = list(stats_r.scalars().all())

    done_h  = sum(s.completed_habits or 0 for s in stats_list)
    skip_h  = sum(s.skipped_habits   or 0 for s in stats_list)
    done_t  = sum(s.completed_tasks  or 0 for s in stats_list)
    focus_m = sum(s.focus_minutes    or 0 for s in stats_list)
    total_h = done_h + skip_h
    pct_h   = round(done_h / total_h * 100) if total_h > 0 else 0

    # Цели
    goals_r = await session.execute(
        select(Goal).where(Goal.user_id == user.id, Goal.is_achieved == False)
    )
    active_goals = [{"title": g.title, "progress": g.progress or 0, "deadline": str(g.deadline) if g.deadline else None}
                    for g in goals_r.scalars().all()]

    # Задачи просроченные
    tasks_r = await session.execute(
        select(Task).where(
            Task.user_id == user.id, Task.is_done == False,
            Task.due_date < today,
        )
    )
    overdue = tasks_r.scalars().all()

    # Настроение за неделю
    moods_r = await session.execute(
        select(MoodLog).where(
            MoodLog.user_id == user.id, MoodLog.date >= week_ago
        )
    )
    moods   = list(moods_r.scalars().all())
    avg_mood = round(sum(m.mood for m in moods) / len(moods), 1) if moods else None

    # Лучший стрик
    best_streak  = max((h.streak_current or 0 for h in habits), default=0)
    worst_habits = sorted(habits, key=lambda h: h.streak_current or 0)[:3]

    return {
        "habits_count":   len(habits),
        "habits_done_pct": pct_h,
        "tasks_done":     done_t,
        "tasks_overdue":  len(list(overdue)),
        "focus_minutes":  focus_m,
        "avg_mood":       avg_mood,
        "best_streak":    best_streak,
        "active_goals":   active_goals[:5],
        "weak_habits":    [h.action for h in worst_habits],
        "discipline":     user.discipline_score,
        "level":          user.level,
        "xp":             user.xp,
    }


async def _generate_plan(user: User, ctx: dict, api_key: str) -> tuple[str, str]:
    style = STYLE_DESCRIPTION.get(user.style, "нейтральный")
    name  = user.name or "друг"

    prompt = f"""Ты персональный ИИ-коуч. Составь план развития на следующую неделю для {name}.

ДАННЫЕ О ПОЛЬЗОВАТЕЛЕ:
- Привычки: {ctx['habits_count']} активных, выполнение {ctx['habits_done_pct']}% на прошлой неделе
- Задач выполнено: {ctx['tasks_done']}, просрочено: {ctx['tasks_overdue']}
- Фокус: {ctx['focus_minutes']} мин
- Настроение: {ctx['avg_mood']}/5 (средн. за неделю)
- Лучший стрик: {ctx['best_streak']} дней
- Проблемные привычки: {', '.join(ctx['weak_habits']) or 'нет'}
- Активные цели: {json.dumps(ctx['active_goals'], ensure_ascii=False)}
- Discipline score: {ctx['discipline']}/100
- Уровень: {ctx['level']}

СТИЛЬ ОБЩЕНИЯ: {style}

ФОРМАТ ОТВЕТА — строго JSON:
{{
  "focus_area": "habits|goals|tasks|balance|recovery",
  "week_title": "Название недели (до 6 слов)",
  "analysis": "1-2 предложения: что прошло хорошо и что нет (конкретные цифры)",
  "recommendations": [
    "Конкретная рекомендация 1 (с цифрой или действием)",
    "Конкретная рекомендация 2",
    "Конкретная рекомендация 3"
  ],
  "motivation": "1 мотивационное предложение в выбранном стиле"
}}

Рекомендации КОНКРЕТНЫЕ: не «улучши привычки», а «пропущено X привычек — попробуй ставить будильник за 5 мин».
Без пояснений вне JSON."""

    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 600, "temperature": 0.4,
            }
        )
    raw = r.json()["choices"][0]["message"]["content"].strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"): raw = raw[4:]
    data = json.loads(raw.strip())

    # Форматируем текст плана
    recs = "\n".join(f"  {i+1}. {rec}" for i, rec in enumerate(data.get("recommendations", [])))
    plan_text = (
        f"🧠 <b>{data.get('week_title', 'План на неделю')}</b>\n\n"
        f"📊 <i>{data.get('analysis', '')}</i>\n\n"
        f"🎯 Рекомендации:\n{recs}\n\n"
        f"💬 {data.get('motivation', '')}"
    )
    focus_area = data.get("focus_area", "balance")
    return plan_text, focus_area