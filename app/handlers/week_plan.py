"""
week_plan.py — Вид на неделю 2.0

Показывает 7 дней вперёд с:
- Привычками на каждый день (по расписанию)
- Задачами с дедлайнами
- Событиями
- Кнопка «Умный план на неделю» — ИИ расставляет задачи по дням
"""
from datetime import date as date_type, timedelta

from aiogram import F, Router
from aiogram.types import CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import Event, Habit, Task, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()

WEEKDAY_MAP = {0:"mon",1:"tue",2:"wed",3:"thu",4:"fri",5:"sat",6:"sun"}
DAYS_RU     = ["Пн","Вт","Ср","Чт","Пт","Сб","Вс"]
MONTHS_RU   = ["","янв","фев","мар","апр","май","июн","июл","авг","сен","окт","ноя","дек"]


@router.callback_query(F.data == "menu:week_plan")
async def week_plan(callback: CallbackQuery) -> None:
    text, kb = await _build_week(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("week:smart_"))
async def week_smart_plan(callback: CallbackQuery) -> None:
    """ИИ-план на неделю — распределяет задачи по дням."""
    from app.config import settings
    from app.services.ai_service import STYLE_DESCRIPTION
    import httpx, json

    if not settings.GROQ_API_KEY:
        await callback.answer("ИИ не настроен", show_alert=True); return

    await callback.message.edit_text("🧠 Составляю план на неделю...")

    today = date_type.today()

    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user   = user_r.scalar_one_or_none()
        if not user:
            await callback.answer(); return

        # Задачи без дедлайна или с дедлайном в ближайшие 14 дней
        tasks_r = await session.execute(
            select(Task).where(
                Task.user_id == user.id,
                Task.is_done == False,
            )
        )
        tasks = [
            t for t in tasks_r.scalars().all()
            if not t.due_date or t.due_date <= today + timedelta(days=14)
        ]

        habits_r = await session.execute(
            select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        )
        habits = list(habits_r.scalars().all())

    tasks_data = [
        {
            "name": t.action,
            "priority": {1:"high",2:"medium",3:"low"}.get(t.priority,"medium"),
            "due": t.due_date.strftime("%Y-%m-%d") if t.due_date else None,
            "recurring": t.recurring,
        }
        for t in tasks[:20]
    ]

    habits_data = [
        {
            "name": h.action,
            "days": h.repeat_days or "every day",
            "duration": h.duration_minutes or 20,
        }
        for h in habits[:10]
    ]

    week_days = [(today + timedelta(days=i)).strftime("%Y-%m-%d (%A)") for i in range(7)]
    style = STYLE_DESCRIPTION.get(user.style, "нейтральный")

    prompt = (
        f"Составь план на неделю для {user.name or 'пользователя'}.\n\n"
        f"Дни недели: {', '.join(week_days)}\n\n"
        f"Задачи которые нужно распределить:\n{json.dumps(tasks_data, ensure_ascii=False)}\n\n"
        f"Привычки (уже запланированы по расписанию, для справки):\n{json.dumps(habits_data, ensure_ascii=False)}\n\n"
        f"Стиль: {style}.\n\n"
        f"Правила:\n"
        f"1. Задачи с дедлайном — ставь не позже дедлайна\n"
        f"2. Высокоприоритетные — в начало недели\n"
        f"3. Не перегружай один день (максимум 4-5 задач)\n"
        f"4. Повторяющиеся задачи — по их расписанию\n\n"
        f"Отвечай только в JSON:\n"
        f'[{{"date": "YYYY-MM-DD", "tasks": ["задача1", "задача2"]}}, ...]\n'
        f"Без пояснений."
    )

    try:
        async with httpx.AsyncClient(timeout=25) as client:
            r = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                json={"model": "llama-3.3-70b-versatile",
                      "messages": [{"role": "user", "content": prompt}],
                      "max_tokens": 1200, "temperature": 0.3}
            )
            raw = r.json()["choices"][0]["message"]["content"].strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"): raw = raw[4:]
            plan = json.loads(raw.strip())
    except Exception as e:
        b = InlineKeyboardBuilder()
        b.button(text="◀️ Назад", callback_data="menu:week_plan")
        await callback.message.edit_text(
            f"❌ Не удалось сгенерировать план: {e}",
            reply_markup=b.as_markup()
        )
        await callback.answer(); return

    # Форматируем
    lines = [f"🧠 <b>Умный план на неделю</b>\n"]
    for day_plan in plan:
        try:
            d = date_type.fromisoformat(day_plan["date"])
            day_label = DAYS_RU[d.weekday()]
            lines.append(f"\n<b>{day_label} {d.strftime('%d.%m')}</b>")
            for task in day_plan.get("tasks", []):
                lines.append(f"  ✅ {task}")
            if not day_plan.get("tasks"):
                lines.append("  <i>Выходной / нет задач</i>")
        except Exception:
            continue

    lines.append("\n<i>Сгенерировано ИИ — корректируй вручную через задачи</i>")

    b = InlineKeyboardBuilder()
    b.button(text="🔄 Перегенерировать", callback_data="week:smart_regen")
    b.button(text="◀️ Назад",            callback_data="menu:week_plan")
    b.adjust(2)

    await callback.message.edit_text("\n".join(lines), reply_markup=b.as_markup(), parse_mode="HTML")
    await callback.answer()


async def _build_week(tg_id: int):
    today = date_type.today()

    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == tg_id))
        user   = user_r.scalar_one_or_none()
        if not user:
            return "Сначала /start", kb_main_menu()

        habits_r = await session.execute(
            select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        )
        all_habits = list(habits_r.scalars().all())

        tasks_r = await session.execute(
            select(Task).where(
                Task.user_id == user.id,
                Task.is_done == False,
                Task.due_date >= today,
                Task.due_date <= today + timedelta(days=7),
            ).order_by(Task.due_date.asc(), Task.priority.asc())
        )
        upcoming_tasks = list(tasks_r.scalars().all())

        events_r = await session.execute(
            select(Event).where(Event.user_id == user.id, Event.is_active == True)
        )
        all_events = list(events_r.scalars().all())

    lines = [f"🗓 <b>Неделя</b>  {today.strftime('%d.%m')} – {(today + timedelta(days=6)).strftime('%d.%m')}\n"]

    for i in range(7):
        d     = today + timedelta(days=i)
        wd    = WEEKDAY_MAP[d.weekday()]
        label = DAYS_RU[d.weekday()]
        is_today = (d == today)

        day_habits = [
            h for h in all_habits
            if not h.repeat_days or wd in h.repeat_days.split(",")
        ]
        day_tasks = [t for t in upcoming_tasks if t.due_date == d]
        day_events = [
            e for e in all_events
            if e.event_date == d or (e.repeat_days and wd in e.repeat_days.split(","))
        ]

        header = f"{'📍 ' if is_today else ''}<b>{label} {d.strftime('%d.%m')}</b>"
        lines.append(f"\n{header}")

        # Привычки
        if day_habits:
            h_names = " · ".join(h.action[:20] for h in day_habits[:4])
            suffix  = f" +{len(day_habits)-4}" if len(day_habits) > 4 else ""
            lines.append(f"  🔥 {h_names}{suffix}")

        # Задачи
        for t in day_tasks[:3]:
            pmap = {1:"🔴",2:"🟡",3:"🟢"}
            p = pmap.get(t.priority,"⬜")
            lines.append(f"  {p} {t.action[:35]}")
        if len(day_tasks) > 3:
            lines.append(f"  <i>+{len(day_tasks)-3} задач</i>")

        # События
        for e in day_events[:2]:
            t_str = f" {e.event_time}" if e.event_time else ""
            lines.append(f"  📅 {e.action[:35]}{t_str}")

        if not day_habits and not day_tasks and not day_events:
            lines.append("  <i>Свободный день</i>")

    b = InlineKeyboardBuilder()
    b.button(text="🧠 ИИ-план на неделю",  callback_data="week:smart_regen")
    b.button(text="➕ Добавить задачу",    callback_data="add_task")
    b.button(text="📅 Сегодня",            callback_data="menu:today")
    b.button(text="◀️ Меню",              callback_data="back:main")
    b.adjust(2, 2)

    return "\n".join(lines), b.as_markup()