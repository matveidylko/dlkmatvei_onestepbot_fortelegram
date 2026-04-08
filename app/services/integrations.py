"""
integrations.py — Интеграции с внешними сервисами

1. Google Calendar — экспорт событий и задач через ics-файл (iCalendar)
   Не требует OAuth — просто генерируем .ics файл
   
2. Notion-style экспорт — Markdown с таблицами, готов к вставке в Notion
   
3. Улучшенный CSV — полный экспорт с датами и метриками
"""
import csv
import io
from datetime import date as date_type, datetime, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    User, Habit, HabitLog, Task, Goal, Event, FocusSession, DailyStats, MoodLog
)


# ─── iCalendar экспорт ────────────────────────────────────────────────────────

def _ical_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _ical_dt(d: date_type, time_str: str | None = None) -> str:
    if time_str:
        try:
            h, m = (int(x) for x in time_str.split(":"))
            return d.strftime(f"%Y%m%dT{h:02d}{m:02d}00")
        except Exception:
            pass
    return d.strftime("%Y%m%d")


async def generate_ical(session: AsyncSession, user: User, days_ahead: int = 30) -> bytes:
    """
    Генерирует .ics файл с событиями и задачами на N дней вперёд.
    Готов к импорту в Google Calendar, Apple Calendar, Outlook.
    """
    today = date_type.today()
    end   = today + timedelta(days=days_ahead)

    # Задачи с дедлайнами
    tasks_r = await session.execute(
        select(Task).where(
            Task.user_id == user.id,
            Task.is_done == False,
            Task.due_date >= today,
            Task.due_date <= end,
        ).order_by(Task.due_date)
    )
    tasks = list(tasks_r.scalars().all())

    # События
    events_r = await session.execute(
        select(Event).where(
            Event.user_id == user.id,
            Event.is_active == True,
        )
    )
    events = list(events_r.scalars().all())

    # Привычки с напоминаниями
    habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    habits = list(habits_r.scalars().all())

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//OneStep Bot//RU",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:OneStep — {_ical_escape(user.name or 'Мой план')}",
        "X-WR-TIMEZONE:Europe/Moscow",
    ]

    uid_counter = 1

    # Задачи → события на дедлайн
    for t in tasks:
        pmap = {1: "🔴 ", 2: "🟡 ", 3: "🟢 "}
        prefix = pmap.get(t.priority, "")
        dt_str = _ical_dt(t.due_date, t.remind_at)
        uid    = f"task-{t.id}@onestep"
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTART:{dt_str}",
            f"DTEND:{dt_str}",
            f"SUMMARY:{_ical_escape(prefix + t.action)}",
            f"DESCRIPTION:OneStep задача",
            f"CATEGORIES:TASK",
            "END:VEVENT",
        ]

    # События
    for e in events:
        if not e.event_date:
            continue
        dt_str = _ical_dt(e.event_date, str(e.event_time) if e.event_time else None)
        uid    = f"event-{e.id}@onestep"
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTART:{dt_str}",
            f"DTEND:{dt_str}",
            f"SUMMARY:{_ical_escape(e.action)}",
            f"CATEGORIES:EVENT",
            "END:VEVENT",
        ]

    # Привычки → повторяющиеся события на следующие 30 дней
    DAYS_RRULE = {
        "mon": "MO", "tue": "TU", "wed": "WE",
        "thu": "TH", "fri": "FR", "sat": "SA", "sun": "SU",
    }
    for h in habits:
        if not h.remind_at:
            continue
        uid = f"habit-{h.id}@onestep"
        dt_str = _ical_dt(today, h.remind_at)

        if h.repeat_days:
            days_list = [DAYS_RRULE.get(d, "") for d in h.repeat_days.split(",") if d in DAYS_RRULE]
            rrule = f"RRULE:FREQ=WEEKLY;BYDAY={','.join(d for d in days_list if d)}"
        else:
            rrule = "RRULE:FREQ=DAILY"

        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTART:{dt_str}",
            f"DTEND:{dt_str}",
            f"SUMMARY:{_ical_escape('🔥 ' + h.action)}",
            rrule,
            f"CATEGORIES:HABIT",
            "END:VEVENT",
        ]

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines).encode("utf-8")


# ─── Notion Markdown ─────────────────────────────────────────────────────────

async def generate_notion_md(session: AsyncSession, user: User) -> bytes:
    """
    Генерирует Markdown файл в стиле Notion:
    - Таблица привычек с трекером за 30 дней
    - Список целей с прогрессом
    - Активные задачи сгруппированные по приоритету
    """
    today   = date_type.today()
    mo_ago  = today - timedelta(days=29)

    habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    habits = list(habits_r.scalars().all())

    goals_r = await session.execute(
        select(Goal).where(Goal.user_id == user.id)
    )
    goals = list(goals_r.scalars().all())

    tasks_r = await session.execute(
        select(Task).where(Task.user_id == user.id, Task.is_done == False)
        .order_by(Task.priority.asc(), Task.due_date.asc())
    )
    tasks = list(tasks_r.scalars().all())

    # HabitLog за 30 дней
    if habits:
        logs_r = await session.execute(
            select(HabitLog).where(
                HabitLog.habit_id.in_([h.id for h in habits]),
                HabitLog.date >= mo_ago,
                HabitLog.completed == True,
            )
        )
        done_set = {(l.habit_id, l.date) for l in logs_r.scalars().all()}
    else:
        done_set = set()

    lines = [
        f"# 📋 OneStep — {user.name or 'Мой план'}",
        f"> Экспорт: {today.strftime('%d.%m.%Y')}\n",
    ]

    # Привычки
    if habits:
        lines += ["## 🔥 Привычки\n"]
        # Заголовок таблицы: последние 14 дней
        dates_14 = [today - timedelta(days=i) for i in range(13, -1, -1)]
        header = "| Привычка | Стрик | " + " | ".join(d.strftime("%d.%m") for d in dates_14) + " |"
        sep    = "|---|---|" + "|".join("---" for _ in dates_14) + "|"
        lines += [header, sep]
        for h in habits:
            row_cells = []
            for d in dates_14:
                row_cells.append("✅" if (h.id, d) in done_set else "·")
            row = f"| {h.action} | 🔥{h.streak_current} | " + " | ".join(row_cells) + " |"
            lines.append(row)
        lines.append("")

    # Цели
    if goals:
        lines += ["## 🎯 Цели\n"]
        for g in goals:
            pct  = g.progress or 0
            bar  = "█" * (pct // 10) + "░" * (10 - pct // 10)
            done = "✅" if g.is_achieved else "🔄"
            dl   = f" · до {g.deadline.strftime('%d.%m.%Y')}" if g.deadline else ""
            lines.append(f"- {done} **{g.title}** {pct}% `{bar}`{dl}")
        lines.append("")

    # Задачи
    if tasks:
        lines += ["## ✅ Задачи\n"]
        pmap = {1: "🔴 Высокий", 2: "🟡 Средний", 3: "🟢 Низкий"}
        current_p = None
        for t in tasks:
            if t.priority != current_p:
                current_p = t.priority
                lines.append(f"\n**{pmap.get(t.priority, 'Задачи')}**")
            dl = f" · {t.due_date.strftime('%d.%m')}" if t.due_date else ""
            lines.append(f"- [ ] {t.action}{dl}")

    return "\n".join(lines).encode("utf-8")


# ─── Расширенный CSV ─────────────────────────────────────────────────────────

async def generate_full_csv_zip(session: AsyncSession, user: User) -> bytes:
    """
    Генерирует ZIP-архив с несколькими CSV файлами:
    - habits.csv  : привычки + лог за 30 дней
    - tasks.csv   : задачи
    - goals.csv   : цели
    - stats.csv   : ежедневная статистика за 90 дней
    - mood.csv    : настроение за 30 дней
    """
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("habits.csv",  (await _habits_csv(session, user)).getvalue())
        zf.writestr("tasks.csv",   (await _tasks_csv(session, user)).getvalue())
        zf.writestr("goals.csv",   (await _goals_csv(session, user)).getvalue())
        zf.writestr("stats.csv",   (await _stats_csv(session, user)).getvalue())
        zf.writestr("mood.csv",    (await _mood_csv(session, user)).getvalue())

    return buf.getvalue()


async def _habits_csv(session, user) -> io.StringIO:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Привычка", "Стрик текущий", "Стрик макс", "Пропусков", "Дни", "Напоминание"])
    habits_r = await session.execute(select(Habit).where(Habit.user_id == user.id))
    for h in habits_r.scalars():
        w.writerow([h.action, h.streak_current, h.streak_total, h.skip_count, h.repeat_days or "каждый день", h.remind_at or "—"])
    return buf


async def _tasks_csv(session, user) -> io.StringIO:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Задача", "Приоритет", "Дедлайн", "Выполнена", "Теги"])
    tasks_r = await session.execute(select(Task).where(Task.user_id == user.id))
    pmap = {1: "Высокий", 2: "Средний", 3: "Низкий"}
    for t in tasks_r.scalars():
        w.writerow([t.action, pmap.get(t.priority, "—"), t.due_date or "—", "Да" if t.is_done else "Нет", t.tags or ""])
    return buf


async def _goals_csv(session, user) -> io.StringIO:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Цель", "Тип", "Прогресс %", "Дедлайн", "Достигнута"])
    goals_r = await session.execute(select(Goal).where(Goal.user_id == user.id))
    for g in goals_r.scalars():
        w.writerow([g.title, g.type, g.progress or 0, g.deadline or "—", "Да" if g.is_achieved else "Нет"])
    return buf


async def _stats_csv(session, user) -> io.StringIO:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Дата", "Привычки выполнено", "Привычки пропущено", "Задач", "Фокус мин"])
    d90 = date_type.today() - timedelta(days=90)
    stats_r = await session.execute(
        select(DailyStats).where(DailyStats.user_id == user.id, DailyStats.date >= d90)
        .order_by(DailyStats.date)
    )
    for s in stats_r.scalars():
        w.writerow([s.date, s.completed_habits, s.skipped_habits, s.completed_tasks, s.focus_minutes])
    return buf


async def _mood_csv(session, user) -> io.StringIO:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Дата", "Настроение (1-5)", "Заметка"])
    d30 = date_type.today() - timedelta(days=30)
    moods_r = await session.execute(
        select(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date >= d30)
        .order_by(MoodLog.date)
    )
    for m in moods_r.scalars():
        w.writerow([m.date, m.mood, m.note or ""])
    return buf