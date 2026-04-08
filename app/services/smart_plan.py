"""
smart_plan.py — ИИ расставляет задачи по временным слотам

Алгоритм:
1. Собираем все задачи и привычки на сегодня с их параметрами
2. Собираем события с фиксированным временем (anchors)
3. Просим ИИ распределить задачи по свободным слотам
4. Возвращаем текстовый план с временными блоками
"""
import httpx
import json
from datetime import date as date_type, datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Event, Habit, HabitLog, Task, User


async def build_smart_plan(
    session: AsyncSession,
    user: User,
    groq_api_key: str,
) -> str:
    """
    Возвращает готовый текстовый план дня с временными слотами.
    """
    today    = date_type.today()
    today_wd = {0:"mon",1:"tue",2:"wed",3:"thu",4:"fri",5:"sat",6:"sun"}[today.weekday()]

    # ── Привычки ──────────────────────────────────────────────────────────────
    habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    all_habits = list(habits_r.scalars().all())
    today_habits = [
        h for h in all_habits
        if not h.repeat_days or today_wd in h.repeat_days.split(",")
    ]

    # Уже выполненные
    done_ids = set()
    if today_habits:
        logs_r = await session.execute(
            select(HabitLog.habit_id).where(
                HabitLog.habit_id.in_([h.id for h in today_habits]),
                HabitLog.date == today, HabitLog.completed == True,
            )
        )
        done_ids = set(logs_r.scalars().all())

    pending_habits = [h for h in today_habits if h.id not in done_ids]

    # ── Задачи на сегодня + просроченные ──────────────────────────────────────
    tasks_r = await session.execute(
        select(Task).where(
            Task.user_id == user.id,
            Task.is_done == False,
            Task.due_date <= today,
        ).order_by(Task.priority.asc())
    )
    tasks = list(tasks_r.scalars().all())[:15]  # максимум 15

    # ── События с фиксированным временем ──────────────────────────────────────
    events_r = await session.execute(
        select(Event).where(Event.user_id == user.id, Event.is_active == True)
    )
    today_events = [
        e for e in events_r.scalars().all()
        if (e.event_date == today or (e.repeat_days and today_wd in e.repeat_days.split(",")))
        and e.event_time
    ]

    # ── Формируем данные для ИИ ────────────────────────────────────────────────
    habits_data = [
        {
            "name": h.action,
            "duration": h.duration_minutes or 20,
            "preferred_time": h.remind_at or None,
        }
        for h in pending_habits
    ]

    tasks_data = [
        {
            "name": t.action,
            "priority": {1:"high",2:"medium",3:"low"}.get(t.priority,"medium"),
            "remind_at": t.remind_at or None,
            "overdue": t.due_date < today if t.due_date else False,
        }
        for t in tasks
    ]

    anchors_data = [
        {"time": e.event_time, "name": e.action}
        for e in sorted(today_events, key=lambda x: x.event_time or "")
    ]

    now_hour = datetime.now().hour
    wake_str = f"{max(now_hour, 7):02d}:00"  # не раньше текущего времени

    prompt = f"""Ты — помощник по планированию дня. Составь расписание на сегодня.

Текущее время: {datetime.now().strftime('%H:%M')}
Начало планирования: {wake_str}
Конец дня: 22:00
Пользователь: {user.name or 'друг'}

Фиксированные события (нельзя двигать):
{json.dumps(anchors_data, ensure_ascii=False, indent=2) if anchors_data else "нет"}

Привычки (нужно вписать в свободные слоты):
{json.dumps(habits_data, ensure_ascii=False, indent=2) if habits_data else "нет"}

Задачи (нужно вписать, high-priority первыми):
{json.dumps(tasks_data, ensure_ascii=False, indent=2) if tasks_data else "нет"}

Правила:
1. Высокоприоритетные задачи — в первой половине дня
2. Привычки с предпочтительным временем — ставить близко к нему
3. Между блоками оставляй 5-15 минут буфер
4. Просроченные задачи — первые
5. Не ставь больше 8 блоков подряд без перерыва
6. Отвечай ТОЛЬКО в формате JSON-списка:
[
  {{"time": "09:00", "type": "habit"|"task"|"event"|"break", "name": "...", "duration": 25}},
  ...
]
Без пояснений, только JSON."""

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_api_key}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 1000,
                    "temperature": 0.3,
                }
            )
            raw = r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return f"❌ ИИ недоступен: {e}"

    # Парсим JSON
    try:
        # Убираем возможные markdown-тэги
        raw = raw.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        plan = json.loads(raw.strip())
    except Exception:
        return "❌ Не удалось разобрать ответ ИИ. Попробуй ещё раз."

    # Форматируем в текст
    lines = [f"🧠 <b>Умный план на сегодня</b>  {today.strftime('%d.%m')}\n"]
    type_icons = {"habit": "🔥", "task": "✅", "event": "📅", "break": "☕"}

    for block in plan:
        time  = block.get("time", "")
        btype = block.get("type", "task")
        name  = block.get("name", "")
        dur   = block.get("duration", "")
        icon  = type_icons.get(btype, "▸")
        dur_str = f"  <i>{dur} мин</i>" if dur else ""
        lines.append(f"<b>{time}</b>  {icon} {name}{dur_str}")

    lines.append(f"\n<i>Сгенерировано ИИ — можно корректировать вручную</i>")
    return "\n".join(lines)