"""
ai_briefing.py — Утренний брифинг и разбивка цели на задачи через Groq
"""
import logging
from datetime import date as date_type

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Goal, Habit, Task, User

logger = logging.getLogger(__name__)
GROQ_URL   = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.3-70b-versatile"


async def generate_morning_briefing(session: AsyncSession, user: User, groq_api_key: str) -> str:
    """Утренний план на день — с учётом привычек и незакрытых задач."""
    today = date_type.today()
    today_str = today.strftime("%A, %d.%m.%Y")

    habits = list((await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )).scalars().all())

    tasks = list((await session.execute(
        select(Task).where(Task.user_id == user.id, Task.is_done == False)
    )).scalars().all())

    # Задачи на сегодня
    today_tasks = [t for t in tasks if t.due_date == today]
    overdue = [t for t in tasks if t.due_date and t.due_date < today]

    habits_str = "\n".join(f"- {h.action} (серия: {h.streak_current} дней)" for h in habits) or "нет"
    today_tasks_str = "\n".join(f"- {t.action}" for t in today_tasks) or "нет"
    overdue_str = "\n".join(f"- {t.action} (просрочена)" for t in overdue) or "нет"

    from app.services.ai_service import STYLE_DESCRIPTION, HARD_PLUS_PROMPT
    style_val  = user.style.value if hasattr(user.style, "value") else user.style
    is_adult   = style_val == "hard_plus"
    style_desc = HARD_PLUS_PROMPT if is_adult else STYLE_DESCRIPTION.get(user.style, "")

    prompt = f"""Составь краткий утренний брифинг для пользователя на {today_str}.

Стиль: {style_desc}
Имя: {user.name or 'пользователь'}
Discipline score: {user.discipline_score}/100

Привычки на сегодня:
{habits_str}

Задачи на сегодня:
{today_tasks_str}

Просроченные задачи:
{overdue_str}

Напиши брифинг в 4-6 предложений:
1. Приветствие под стиль
2. Что важно сделать сегодня
3. На какую привычку обратить особое внимание
4. Мотивирующий финал под стиль
Отвечай на русском языке."""

    return await _ask_groq(prompt, groq_api_key, max_tokens=400)


async def breakdown_goal_to_tasks(
    user: User,
    goal_title: str,
    goal_description: str | None,
    groq_api_key: str,
) -> list[str]:
    """Разбивает цель на список конкретных задач. Возвращает список строк."""
    from app.services.ai_service import STYLE_DESCRIPTION, HARD_PLUS_PROMPT
    style_desc = STYLE_DESCRIPTION.get(user.style, "")

    desc_part = f"\nОписание: {goal_description}" if goal_description else ""
    prompt = f"""Разбей цель на 5-7 конкретных задач.

Цель: «{goal_title}»{desc_part}
Стиль: {style_desc}

Верни ТОЛЬКО нумерованный список задач, без вступления и пояснений.
Каждая задача — одна конкретная действия (не более 60 символов).
Отвечай на русском языке."""

    text = await _ask_groq(prompt, groq_api_key, max_tokens=300)
    tasks = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        # Убираем нумерацию: "1. ", "1) ", "- "
        import re
        clean = re.sub(r'^[\d]+[.)]\s*|^[-•]\s*', '', line).strip()
        if clean and len(clean) > 3:
            tasks.append(clean)
    return tasks[:7]


async def _ask_groq(prompt: str, api_key: str, max_tokens: int = 400) -> str:
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": GROQ_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": max_tokens,
                    "temperature": 0.7,
                },
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.error(f"Groq briefing error: {e}")
        return "ИИ временно недоступен. Попробуй позже."