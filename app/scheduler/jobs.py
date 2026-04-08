"""
jobs.py — APScheduler 2.0: умные пуши, часовые пояса, персональное время брифинга
"""
import asyncio
import logging
from datetime import date as date_type, datetime, timedelta

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.config import settings
from app.services.daily_checkin import build_daily_checkin
from app.database.models import (
    DailyStats, Event, Goal, Habit, HabitLog, Task, User, UserStyle
)
from app.database.session import async_session_factory

logger = logging.getLogger(__name__)

scheduler: AsyncIOScheduler | None = None

# Офсеты часовых поясов относительно UTC
TZ_OFFSETS = {
    "utc0":  0, "utc3":  3, "utc5":  5,
    "utc7":  7, "utc8":  8, "utc10": 10,
}


def get_scheduler() -> AsyncIOScheduler:
    global scheduler
    if scheduler is None:
        scheduler = AsyncIOScheduler(timezone="UTC")
    return scheduler


def _user_local_hour(user: User, utc_hour: int) -> int:
    """Переводит UTC час в локальный час пользователя."""
    offset = TZ_OFFSETS.get(user.timezone or "utc3", 3)
    return (utc_hour + offset) % 24


def _utc_hour_for_user(user: User, local_hour: int) -> int:
    """Переводит локальный час пользователя в UTC."""
    offset = TZ_OFFSETS.get(user.timezone or "utc3", 3)
    return (local_hour - offset) % 24


# ─── Регистрация напоминаний привычек ─────────────────────────────────────────

def register_habit_reminder(bot: Bot, habit: Habit, user: User) -> None:
    if not habit.remind_at:
        return
    s = get_scheduler()
    local_h, local_m = map(int, habit.remind_at.split(":"))
    utc_h = _utc_hour_for_user(user, local_h)
    days  = habit.repeat_days.split(",") if habit.repeat_days else None
    dow   = ",".join(days) if days else "mon,tue,wed,thu,fri,sat,sun"
    job_id = f"habit_reminder_{habit.id}"
    s.add_job(
        _send_habit_reminder,
        trigger="cron",
        hour=utc_h, minute=local_m,
        day_of_week=dow,
        id=job_id, replace_existing=True,
        args=[bot, habit.id, user.telegram_id],
    )
    logger.info(f"Habit reminder: {job_id} local={habit.remind_at} utc={utc_h}:{local_m:02d}")


def register_task_reminder(bot: Bot, task: Task, user: User) -> None:
    if not task.remind_at:
        return
    s = get_scheduler()
    local_h, local_m = map(int, task.remind_at.split(":"))
    utc_h = _utc_hour_for_user(user, local_h)
    now = datetime.utcnow()
    run_date = now.replace(hour=utc_h, minute=local_m, second=0, microsecond=0)
    if run_date <= now:
        return
    job_id = f"task_reminder_{task.id}"
    s.add_job(
        _send_task_reminder,
        trigger="date",
        run_date=run_date,
        id=job_id, replace_existing=True,
        args=[bot, task.id, user.telegram_id],
    )
    logger.info(f"Task reminder: {job_id} at UTC {utc_h}:{local_m:02d}")


def register_event_reminder(bot: Bot, event: Event, user: User) -> None:
    if not event.remind_at:
        return
    s = get_scheduler()
    local_h, local_m = map(int, event.remind_at.split(":"))
    utc_h = _utc_hour_for_user(user, local_h)
    job_id = f"event_reminder_{event.id}"
    if event.repeat_days:
        s.add_job(
            _send_event_reminder,
            trigger="cron",
            hour=utc_h, minute=local_m,
            day_of_week=event.repeat_days,
            id=job_id, replace_existing=True,
            args=[bot, event.id, user.telegram_id],
        )
    else:
        now = datetime.utcnow()
        run_date = now.replace(hour=utc_h, minute=local_m, second=0, microsecond=0)
        if run_date > now:
            s.add_job(
                _send_event_reminder,
                trigger="date",
                run_date=run_date,
                id=job_id, replace_existing=True,
                args=[bot, event.id, user.telegram_id],
            )
    logger.info(f"Event reminder: {job_id}")


def remove_job(job_id: str) -> None:
    s = get_scheduler()
    try:
        s.remove_job(job_id)
        logger.info(f"Removed job: {job_id}")
    except Exception:
        pass


# ─── Регистрация персонального брифинга ───────────────────────────────────────

def register_user_morning_briefing(bot: Bot, user: User) -> None:
    """Регистрирует персональный брифинг с учётом кастомного времени, архетипа и таймзоны."""
    if not getattr(user, "notify_morning", True):
        return
    s = get_scheduler()
    # Smart Push 3.0
    if not getattr(user, "custom_morning_time", None) and getattr(user, "archetype", None):
        from app.services.smart_push import get_schedule
        schedule = get_schedule(user.archetype)
        morning_time = f"{schedule['morning_brief']:02d}:00"
    else:
        morning_time = getattr(user, "custom_morning_time", None) or "08:00"
    local_h, local_m = map(int, morning_time.split(":"))
    utc_h = _utc_hour_for_user(user, local_h)
    s.add_job(
        _morning_briefing_user,
        trigger="cron",
        hour=utc_h, minute=local_m,
        id=f"morning_briefing_{user.id}",
        replace_existing=True,
        args=[bot, user.id],
    )
    logger.info(f"Morning briefing user_{user.id}: local={morning_time} utc={utc_h}:{local_m:02d}")


# ─── Восстановление при старте ────────────────────────────────────────────────

async def restore_all_jobs(bot: Bot) -> None:
    async with async_session_factory() as session:
        habits_r = await session.execute(
            select(Habit).where(Habit.is_active == True, Habit.remind_at.isnot(None))
        )
        for habit in habits_r.scalars().all():
            user_r = await session.execute(select(User).where(User.id == habit.user_id))
            user = user_r.scalar_one_or_none()
            if user:
                register_habit_reminder(bot, habit, user)

        tasks_r = await session.execute(
            select(Task).where(Task.is_done == False, Task.remind_at.isnot(None))
        )
        for task in tasks_r.scalars().all():
            user_r = await session.execute(select(User).where(User.id == task.user_id))
            user = user_r.scalar_one_or_none()
            if user:
                register_task_reminder(bot, task, user)

        events_r = await session.execute(
            select(Event).where(Event.is_active == True, Event.remind_at.isnot(None))
        )
        for event in events_r.scalars().all():
            user_r = await session.execute(select(User).where(User.id == event.user_id))
            user = user_r.scalar_one_or_none()
            if user:
                register_event_reminder(bot, event, user)

        # Персональные брифинги для каждого пользователя
        users_r = await session.execute(select(User))
        for user in users_r.scalars().all():
            register_user_morning_briefing(bot, user)

    logger.info("All jobs restored")


# ─── Системные джобы ─────────────────────────────────────────────────────────

def register_system_jobs(bot: Bot) -> None:
    s = get_scheduler()
    # Ночная проверка — запускается каждый час и обрабатывает пользователей у которых полночь
    s.add_job(
        _nightly_check, trigger="cron", minute=59,
        id="nightly_check", replace_existing=True, args=[bot],
    )
    # Итог дня — каждый час, шлём тем у кого 20:00 по локальному
    s.add_job(
        _daily_report, trigger="cron", minute=0,
        id="daily_report", replace_existing=True, args=[bot],
    )
    # Итог недели — каждое воскресенье, проверяем у кого 19:00
    s.add_job(
        _weekly_review, trigger="cron",
        day_of_week="sun", minute=0,
        id="weekly_review", replace_existing=True, args=[bot],
    )
    # Дедлайн-предупреждения — каждый день в 9 UTC
    s.add_job(
        _deadline_warnings, trigger="cron",
        hour=9, minute=0,
        id="deadline_warnings", replace_existing=True, args=[bot],
    )
    s.add_job(
        _buddy_challenge_check, trigger="cron",
        hour=20, minute=30,
        id="buddy_challenge_check", replace_existing=True, args=[bot],
    )
    logger.info("System jobs registered")


# ─── Тексты умных пушей ───────────────────────────────────────────────────────

PUSH_TEXTS = {
    UserStyle.soft: {
        1: "Эй, ты не забыл про «{habit}»? 🙂 Ещё есть время сегодня!",
        2: "Уже 2 дня без «{habit}» 😟 Серия прервана. Вернёмся?",
        3: "{days} дней без «{habit}» 💔 Начни сегодня — хотя бы 5 минут.",
    },
    UserStyle.neutral: {
        1: "Напоминаю: «{habit}» ещё не выполнено сегодня.",
        2: "2 дня подряд без «{habit}». Серия сброшена. Возвращайся.",
        3: "{days} дней пропуска «{habit}». Маленький шаг лучше нуля.",
    },
    UserStyle.hard: {
        1: "«{habit}» — не сделано. Ещё есть время. Используй его.",
        2: "2 дня — это уже откат. «{habit}» ждёт. Хватит откладывать.",
        3: "{days} дней — это привычка НЕ делать. «{habit}». Сегодня. Без отговорок.",
    },
}


def _get_push_text(habit: Habit, style) -> str:
    style_key = style if isinstance(style, UserStyle) else UserStyle.neutral
    # hard_plus использует тот же шаблон что и hard, ИИ потом заменит текст
    if style_key == UserStyle.hard_plus:
        style_key = UserStyle.hard
    texts = PUSH_TEXTS.get(style_key, PUSH_TEXTS[UserStyle.neutral])
    key = min(habit.skip_count or 0, 3)
    tmpl = texts.get(key, texts[3])
    return tmpl.format(habit=habit.action, days=habit.skip_count or 0)


def _kb_habit_push(habit_id: int, skip_count: int = 0):
    """Inline-кнопки в пуше привычки."""
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    b = InlineKeyboardBuilder()
    b.button(text="✅ Сделал!", callback_data=f"done_habit:{habit_id}")
    b.button(text="⏱ Фокус",   callback_data=f"focus_habit:{habit_id}")
    if skip_count >= 2:
        b.button(text="🤔 Почему пропуск?", callback_data=f"why_skip:{habit_id}")
        b.adjust(2, 1)
    else:
        b.button(text="⏭ Пропуск", callback_data=f"skip_habit:{habit_id}")
        b.adjust(2, 1)
    return b.as_markup()


def _kb_task_push(task_id: int):
    """Inline-кнопки в пуше задачи."""
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    b = InlineKeyboardBuilder()
    b.button(text="✅ Выполнено", callback_data=f"done_task:{task_id}")
    b.button(text="📋 Открыть",  callback_data=f"view_task:{task_id}")
    b.adjust(2)
    return b.as_markup()


# ─── Async job functions ──────────────────────────────────────────────────────

async def _send_habit_reminder(bot: Bot, habit_id: int, telegram_id: int) -> None:
    """Умное напоминание — проверяет выполнение, учитывает серию и паттерны."""
    async with async_session_factory() as session:
        r = await session.execute(select(Habit).where(Habit.id == habit_id))
        habit = r.scalar_one_or_none()
        if not habit or not habit.is_active:
            return

        user_r = await session.execute(select(User).where(User.telegram_id == telegram_id))
        user   = user_r.scalar_one_or_none()

        today = date_type.today()
        log_r = await session.execute(
            select(HabitLog).where(
                HabitLog.habit_id == habit_id,
                HabitLog.date == today,
                HabitLog.completed == True,
            )
        )
        if log_r.scalar_one_or_none():
            return  # уже выполнена

        skip   = habit.skip_count or 0
        streak = habit.streak_current or 0

    # Формируем контекстный пуш
    streak_line = f"\n🔥 Серия: {streak} дней — не ломай!" if streak >= 7 else (
                  f"\n🔥 Серия: {streak} дней" if streak > 0 else "")

    if skip >= 3 and settings.GROQ_API_KEY and user:
        # ИИ-пуш для затяжных пропусков
        try:
            from app.services.ai_service import generate_smart_push
            text = await generate_smart_push(
                user, habit.action, skip, settings.GROQ_API_KEY
            )
        except Exception:
            text = f"⏰ <b>{habit.action}</b>\n\n{skip} дней без этой привычки. Сегодня?"
    elif streak >= 14:
        # Мотивация на рекордную серию
        text = (
            f"⏰ <b>Время для привычки!</b>\n\n"
            f"🔥 {habit.action}\n"
            f"💎 Серия {streak} дней — ты на огне! Не останавливайся."
        )
    else:
        text = (
            f"⏰ <b>Время для привычки!</b>\n\n"
            f"🔥 {habit.action}"
            f"{streak_line}"
        )

    try:
        await bot.send_message(
            telegram_id, text,
            reply_markup=_kb_habit_push(habit_id),
            parse_mode="HTML"
        )
    except Exception as e:
        logger.warning(f"Habit reminder failed ({telegram_id}): {e}")


async def _send_task_reminder(bot: Bot, task_id: int, telegram_id: int) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(Task).where(Task.id == task_id))
        task = r.scalar_one_or_none()
    if not task or task.is_done:
        return
    pmap = {1: "🔴", 2: "🟡", 3: "🟢"}
    p = pmap.get(task.priority, "⬜️")
    try:
        await bot.send_message(
            telegram_id,
            f"⏰ <b>Напоминание о задаче</b>\n\n"
            f"{p} {task.action}",
            reply_markup=_kb_task_push(task_id),
            parse_mode="HTML"
        )
    except Exception as e:
        logger.warning(f"Task reminder failed ({telegram_id}): {e}")


async def _send_event_reminder(bot: Bot, event_id: int, telegram_id: int) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(Event).where(Event.id == event_id))
        event = r.scalar_one_or_none()
    if not event or not event.is_active:
        return
    try:
        await bot.send_message(
            telegram_id,
            f"📅 <b>Напоминание о событии</b>\n\n{event.action}",
            parse_mode="HTML"
        )
    except Exception as e:
        logger.warning(f"Event reminder failed ({telegram_id}): {e}")


async def _morning_briefing_user(bot: Bot, user_id: int) -> None:
    """Персональный утренний брифинг для одного пользователя."""
    from app.config import settings
    if not settings.GROQ_API_KEY:
        return
    from app.services.ai_briefing import generate_morning_briefing
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.id == user_id))
        user = r.scalar_one_or_none()
        if not user or not getattr(user, "notify_morning", True):
            return
        try:
            text = await generate_morning_briefing(session, user, settings.GROQ_API_KEY)
            name = user.name or ""
            await bot.send_message(
                user.telegram_id,
                f"🌅 <b>Доброе утро, {name}!</b>\n\n{text}",
                parse_mode="HTML"
            )
        except Exception as e:
            logger.warning(f"Morning briefing failed (user_{user_id}): {e}")


async def _nightly_check(bot: Bot) -> None:
    """Каждый час в :59 — проверяет у кого сейчас 23:xx по локальному времени."""
    from app.config import settings
    utc_now = datetime.utcnow()
    today   = date_type.today()

    async with async_session_factory() as session:
        habits_r = await session.execute(select(Habit).where(Habit.is_active == True))
        habits = list(habits_r.scalars().all())

        for habit in habits:
            user_r = await session.execute(select(User).where(User.id == habit.user_id))
            user = user_r.scalar_one_or_none()
            if not user:
                continue

            # Проверяем — сейчас полночь по локальному времени пользователя?
            local_hour = _user_local_hour(user, utc_now.hour)
            if local_hour != 23:
                continue

            # Умные пуши отключены?
            if not getattr(user, "notify_smart_push", True):
                continue

            # Проверяем — была ли запись о выполнении сегодня
            log_r = await session.execute(
                select(HabitLog).where(
                    HabitLog.habit_id == habit.id,
                    HabitLog.date == today,
                    HabitLog.completed == True,
                )
            )
            if log_r.scalar_one_or_none():
                continue

            # Сегодня входит в расписание?
            if habit.repeat_days:
                today_code = today.strftime("%a").lower()[:3]
                if today_code not in habit.repeat_days:
                    continue

            # Проверяем заморозку — если активна в эту неделю, стрик НЕ обнуляем
            from datetime import date as _date
            current_week = _date.today().isocalendar()[1]
            if getattr(habit, "freeze_last_week", None) == current_week:
                # Заморозка уже использована сегодня — пропуск засчитан без сброса
                habit.skip_count = (habit.skip_count or 0) + 1
            else:
                # Обычный пропуск — сбрасываем стрик
                habit.streak_current = 0
                habit.skip_count = (habit.skip_count or 0) + 1

            stats_r = await session.execute(
                select(DailyStats).where(
                    DailyStats.user_id == user.id, DailyStats.date == today
                )
            )
            stats = stats_r.scalar_one_or_none()
            if stats:
                stats.skipped_habits = (stats.skipped_habits or 0) + 1
            else:
                session.add(DailyStats(user_id=user.id, date=today, skipped_habits=1))

            await session.commit()

            # Генерируем пуш
            text = _get_push_text(habit, user.style)
            if settings.GROQ_API_KEY and (habit.skip_count or 0) >= 2:
                try:
                    from app.services.ai_service import generate_smart_push
                    text = await generate_smart_push(
                        user, habit.action, habit.skip_count, settings.GROQ_API_KEY
                    )
                except Exception:
                    pass

            try:
                await bot.send_message(
                    user.telegram_id, text,
                    reply_markup=_kb_habit_push(habit.id)
                )
            except Exception as e:
                logger.warning(f"Smart push failed ({user.telegram_id}): {e}")


async def _daily_report(bot: Bot) -> None:
    """Каждый час в :00 — итог дня 2.0 тем у кого сейчас 20:xx по локальному."""
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    utc_now = datetime.utcnow()

    async with async_session_factory() as session:
        users_r = await session.execute(select(User))
        users   = list(users_r.scalars().all())

        for user in users:
            if not getattr(user, "notify_daily_report", True):
                continue
            local_hour = _user_local_hour(user, utc_now.hour)
            if local_hour != 20:
                continue

            try:
                text, has_note = await build_daily_checkin(
                    session, user, settings.GROQ_API_KEY
                )
            except Exception as e:
                logger.warning(f"build_daily_checkin failed: {e}")
                continue

            b = InlineKeyboardBuilder()
            b.button(text="😌 Настроение", callback_data="today:mood_start")
            if not has_note:
                b.button(text="📝 Заметка",  callback_data="today:note_start")
            b.button(text="📊 Полная статистика", callback_data="menu:stats")
            b.button(text="📅 К плану дня",       callback_data="menu:today")
            b.adjust(2, 2) if not has_note else b.adjust(1, 2)

            try:
                await bot.send_message(
                    user.telegram_id, text,
                    reply_markup=b.as_markup(),
                    parse_mode="HTML"
                )
            except Exception as e:
                logger.warning(f"Daily report failed ({user.telegram_id}): {e}")


async def _weekly_review(bot: Bot) -> None:
    """Воскресенье 19:00 локального — умный итог недели с ИИ-инсайтом."""
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    utc_now    = datetime.utcnow()
    today      = date_type.today()
    week_start = today - timedelta(days=6)

    async with async_session_factory() as session:
        users_r = await session.execute(select(User))
        users   = list(users_r.scalars().all())

        for user in users:
            if not getattr(user, "notify_weekly", True):
                continue
            local_hour = _user_local_hour(user, utc_now.hour)
            if local_hour != 19:
                continue

            # Статистика за 7 дней
            stats_r = await session.execute(
                select(DailyStats).where(
                    DailyStats.user_id == user.id,
                    DailyStats.date >= week_start,
                )
            )
            stats_list = list(stats_r.scalars().all())

            done_h  = sum(s.completed_habits or 0 for s in stats_list)
            skip_h  = sum(s.skipped_habits   or 0 for s in stats_list)
            done_t  = sum(s.completed_tasks  or 0 for s in stats_list)
            focus_m = sum(s.focus_minutes    or 0 for s in stats_list)

            total = done_h + skip_h
            pct   = round(done_h / total * 100) if total > 0 else 0
            bar   = "█" * round(pct / 10) + "░" * (10 - round(pct / 10))

            # Настроение за неделю
            from app.database.models import MoodLog
            moods_r = await session.execute(
                select(MoodLog).where(
                    MoodLog.user_id == user.id,
                    MoodLog.date >= week_start,
                ).order_by(MoodLog.date.asc())
            )
            moods = list(moods_r.scalars().all())
            avg_mood = round(sum(m.mood for m in moods) / len(moods), 1) if moods else None
            mood_line = f"\n😌 Среднее настроение: <b>{avg_mood}/5</b>" if avg_mood else ""

            # Лучший стрик недели
            from app.database.models import Habit
            habits_r = await session.execute(
                select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
            )
            habits = list(habits_r.scalars().all())
            best_streak = max((h.streak_current or 0 for h in habits), default=0)
            best_name   = next((h.action for h in habits if h.streak_current == best_streak), None)

            # Вердикт
            if pct >= 85:   verdict, v_emoji = "Выдающаяся неделя!", "🌟"
            elif pct >= 70: verdict, v_emoji = "Сильная неделя!", "💪"
            elif pct >= 50: verdict, v_emoji = "Неделя с потенциалом.", "🙂"
            elif total == 0: verdict, v_emoji = "Неделя без данных.", "📭"
            else:            verdict, v_emoji = "Следующая будет лучше!", "⚡️"

            name = user.name or ""

            text = (
                f"{v_emoji} <b>Итог недели{', ' + name if name else ''}</b>\n"
                f"<i>{week_start.strftime('%d.%m')} — {today.strftime('%d.%m')}</i>\n\n"
                f"🔥 Привычки: <b>{done_h}/{total}</b>\n"
                f"<code>{bar}</code>  {pct}%\n\n"
                f"✅ Задач выполнено: <b>{done_t}</b>\n"
                f"⏱ Фокус: <b>{focus_m} мин</b>"
                f"{mood_line}"
            )

            if best_streak >= 7 and best_name:
                text += f"\n\n🔥 Лучший стрик: <b>{best_name}</b> — {best_streak} дней"

            # ИИ-инсайт за неделю
            if settings.GROQ_API_KEY:
                try:
                    from app.services.ai_service import STYLE_DESCRIPTION
                    style = STYLE_DESCRIPTION.get(user.style, "нейтральный")
                    prompt = (
                        f"Дай один конкретный инсайт по итогу недели — 1-2 предложения.\n"
                        f"Данные: {done_h}/{total} привычек ({pct}%), "
                        f"{done_t} задач, {focus_m} мин фокуса"
                        + (f", среднее настроение {avg_mood}/5" if avg_mood else "") + ".\n"
                        f"Имя: {name or 'друг'}. Стиль: {style}.\n"
                        f"Инсайт конкретный — по цифрам, не абстрактный. Без вступлений."
                    )
                    async with __import__('httpx').AsyncClient(timeout=8) as client:
                        r = await client.post(
                            "https://api.groq.com/openai/v1/chat/completions",
                            headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                            json={"model": "llama-3.3-70b-versatile",
                                  "messages": [{"role": "user", "content": prompt}],
                                  "max_tokens": 120, "temperature": 0.7}
                        )
                        insight = r.json()["choices"][0]["message"]["content"].strip()
                        text += f"\n\n💬 <i>{insight}</i>"
                except Exception:
                    pass

            text += f"\n\n{verdict}"

            b = InlineKeyboardBuilder()
            b.button(text="📊 Статистика недели", callback_data="stats:week")
            b.button(text="📅 Планы на неделю",   callback_data="menu:week_plan")
            b.button(text="🎯 Мои цели",          callback_data="menu:goals")
            b.adjust(2, 1)

            try:
                await bot.send_message(
                    user.telegram_id, text,
                    reply_markup=b.as_markup(),
                    parse_mode="HTML"
                )
            except Exception as e:
                logger.warning(f"Weekly review failed ({user.telegram_id}): {e}")


async def _deadline_warnings(bot: Bot) -> None:
    """09:00 UTC — предупреждения о задачах и целях с дедлайном через 1-3 дня."""
    today = date_type.today()
    warn_date = today + timedelta(days=3)

    async with async_session_factory() as session:
        # Задачи с дедлайном через ≤3 дней
        tasks_r = await session.execute(
            select(Task).where(
                Task.is_done == False,
                Task.due_date.isnot(None),
                Task.due_date >= today,
                Task.due_date <= warn_date,
            )
        )
        tasks = list(tasks_r.scalars().all())

        # Цели с дедлайном через ≤3 дней
        goals_r = await session.execute(
            select(Goal).where(
                Goal.is_achieved == False,
                Goal.deadline.isnot(None),
                Goal.deadline >= today,
                Goal.deadline <= warn_date,
            )
        )
        goals = list(goals_r.scalars().all())

        # Группируем по пользователям
        user_items: dict[int, dict] = {}
        for task in tasks:
            if task.user_id not in user_items:
                user_items[task.user_id] = {"tasks": [], "goals": []}
            user_items[task.user_id]["tasks"].append(task)
        for goal in goals:
            if goal.user_id not in user_items:
                user_items[goal.user_id] = {"tasks": [], "goals": []}
            user_items[goal.user_id]["goals"].append(goal)

        for user_id, items in user_items.items():
            user_r = await session.execute(select(User).where(User.id == user_id))
            user = user_r.scalar_one_or_none()
            if not user or not getattr(user, "notify_deadline_warn", True):
                continue

            lines = ["🚨 <b>Приближаются дедлайны!</b>\n"]
            for task in items["tasks"]:
                delta = (task.due_date - today).days
                dl = "сегодня ⚡️" if delta == 0 else f"через {delta} дн."
                pmap = {1: "🔴", 2: "🟡", 3: "🟢"}
                p = pmap.get(task.priority, "⬜️")
                lines.append(f"{p} <b>{task.action}</b> — {dl}")

            for goal in items["goals"]:
                delta = (goal.deadline - today).days
                dl = "сегодня ⚡️" if delta == 0 else f"через {delta} дн."
                lines.append(f"🎯 <b>{goal.title}</b> — {dl}")

            try:
                await bot.send_message(
                    user.telegram_id,
                    "\n".join(lines),
                    parse_mode="HTML"
                )
            except Exception as e:
                logger.warning(f"Deadline warning failed ({user.telegram_id}): {e}")

async def _buddy_challenge_check(bot: Bot) -> None:
    """20:30 UTC — напоминание партнёрам кто не отметил вызов сегодня."""
    from app.database.models import BuddyChallenge, BuddyChallengeLog, BuddyPair, BuddyStatus
    today = date_type.today()

    async with async_session_factory() as session:
        # Все активные пары
        pairs_r = await session.execute(
            select(BuddyPair).where(BuddyPair.status == BuddyStatus.active)
        )
        pairs = list(pairs_r.scalars().all())

        for pair in pairs:
            # Активные вызовы этой пары
            challenges_r = await session.execute(
                select(BuddyChallenge).where(
                    BuddyChallenge.pair_id   == pair.id,
                    BuddyChallenge.is_active == True,
                    BuddyChallenge.end_date  >= today,
                )
            )
            challenges = list(challenges_r.scalars().all())
            if not challenges:
                continue

            for uid in [pair.requester_id, pair.partner_id]:
                user_r = await session.execute(select(User).where(User.id == uid))
                user   = user_r.scalar_one_or_none()
                if not user:
                    continue

                # Проверяем каждый вызов
                undone = []
                for ch in challenges:
                    log_r = await session.execute(
                        select(BuddyChallengeLog).where(
                            BuddyChallengeLog.challenge_id == ch.id,
                            BuddyChallengeLog.user_id      == uid,
                            BuddyChallengeLog.date         == today,
                            BuddyChallengeLog.completed    == True,
                        )
                    )
                    if not log_r.scalar_one_or_none():
                        undone.append(ch.title)

                if not undone:
                    continue

                titles = "\n".join(f"• {t}" for t in undone[:3])
                try:
                    await bot.send_message(
                        user.telegram_id,
                        f"⏰ <b>Не забудь отметить вызовы!</b>\n\n"
                        f"{titles}\n\n"
                        f"Партнёр ждёт твоего отчёта 💪 /buddy",
                        parse_mode="HTML"
                    )
                except Exception as e:
                    logger.warning(f"Buddy reminder failed ({user.telegram_id}): {e}")


async def check_bets(bot) -> None:
    """Ежедневно обновляет прогресс ставок и завершает просроченные."""
    from app.database.models import Bet, BetStatus, HabitLog
    today = date_type.today()
    yesterday = today - timedelta(days=1)

    async with async_session_factory() as session:
        active_r = await session.execute(
            select(Bet).where(Bet.status == BetStatus.active)
        )
        bets = list(active_r.scalars())

        for bet in bets:
            # Проверяем выполнена ли привычка вчера
            # Проверяем что привычка не удалена
            habit_r = await session.execute(
                select(Habit).where(
                    Habit.id        == bet.habit_id,
                    Habit.is_active == True,
                )
            )
            active_habit = habit_r.scalar_one_or_none()
            if not active_habit:
                # Привычка удалена — отменяем ставку, возвращаем Stars
                bet.status = BetStatus.cancelled
                user_r2 = await session.execute(
                    select(User).where(User.id == bet.user_id)
                )
                u2 = user_r2.scalar_one_or_none()
                if u2 and bet.tx_id:
                    try:
                        await bot.refund_star_payment(
                            user_id=u2.telegram_id,
                            telegram_payment_charge_id=bet.tx_id
                        )
                    except Exception:
                        pass
                    try:
                        await bot.send_message(
                            u2.telegram_id,
                            "⚠️ Привязанная привычка была удалена — ставка отменена, Stars возвращены.",
                            parse_mode="HTML"
                        )
                    except Exception:
                        pass
                continue

            log_r = await session.execute(
                select(HabitLog).where(
                    HabitLog.habit_id  == bet.habit_id,
                    HabitLog.date      == yesterday,
                    HabitLog.completed == True,
                )
            )
            done_yesterday = log_r.scalar_one_or_none()

            if done_yesterday:
                bet.days_done += 1
            
            # Проверяем дедлайн
            if today > bet.deadline:
                if bet.days_done >= bet.days_target:
                    # ПОБЕДА
                    bet.status = BetStatus.won
                    user_r = await session.execute(
                        select(User).where(User.id == bet.user_id)
                    )
                    user = user_r.scalar_one_or_none()
                    if user:
                        # Возврат Stars через refund
                        try:
                            await bot.refund_star_payment(
                                user_id=user.telegram_id,
                                telegram_payment_charge_id=bet.tx_id
                            )
                        except Exception:
                            pass  # refund не всегда возможен
                        # XP бонус ×2
                        from app.services.gamification import award_xp
                        await award_xp(session, user, bet.amount_stars * 2, "bet_won")
                        try:
                            from app.handlers.bets import CHARITIES
                            await bot.send_message(
                                user.telegram_id,
                                f"🏆 <b>Ты выиграл ставку!</b>\n\n"
                                f"Серия: <b>{bet.days_done}/{bet.days_target} дней</b>\n"
                                f"Stars возвращены на счёт.\n"
                                f"Бонус: +{bet.amount_stars * 2} XP 🎉",
                                parse_mode="HTML"
                            )
                        except Exception:
                            pass
                else:
                    # ПРОИГРЫШ
                    bet.status = BetStatus.lost
                    user_r = await session.execute(
                        select(User).where(User.id == bet.user_id)
                    )
                    user = user_r.scalar_one_or_none()
                    if user:
                        from app.handlers.bets import CHARITIES
                        charity_name = bet.charity
                        charity_url  = next(
                            (url for _, (name, url) in CHARITIES.items() if name == charity_name),
                            "#"
                        )
                        try:
                            from aiogram.utils.keyboard import InlineKeyboardBuilder
                            b = InlineKeyboardBuilder()
                            b.button(text=f"❤️ Сделать донат", url=charity_url)
                            b.button(text="🪦 Новая ставка", callback_data="bet:new")
                            b.adjust(1)
                            await bot.send_message(
                                user.telegram_id,
                                f"💀 <b>Ставка проиграна.</b>\n\n"
                                f"Выполнено: <b>{bet.days_done}/{bet.days_target} дней</b>\n"
                                f"<b>{bet.amount_stars} Stars</b> идут в <b>{charity_name}</b>\n\n"
                                f"Нажми кнопку ниже чтобы сделать донат.\n"
                                f"<i>Это твоё слово.</i>",
                                reply_markup=b.as_markup(),
                                parse_mode="HTML"
                            )
                        except Exception:
                            pass
            elif not done_yesterday and bet.days_done < (yesterday - bet.started_at).days:
                # Пропуск в середине — провал
                bet.status = BetStatus.lost
                user_r = await session.execute(select(User).where(User.id == bet.user_id))
                user = user_r.scalar_one_or_none()
                if user:
                    from app.handlers.bets import CHARITIES
                    charity_url = next(
                        (url for _, (name, url) in CHARITIES.items() if name == bet.charity), "#"
                    )
                    try:
                        from aiogram.utils.keyboard import InlineKeyboardBuilder
                        b = InlineKeyboardBuilder()
                        b.button(text="❤️ Сделать донат", url=charity_url)
                        b.button(text="🪦 Реванш!", callback_data="bet:new")
                        b.adjust(1)
                        await bot.send_message(
                            user.telegram_id,
                            f"😈 <b>Серия прервана. Ставка проиграна.</b>\n\n"
                            f"<b>{bet.amount_stars} Stars</b> уходят в <b>{bet.charity}</b>\n\n"
                            f"<i>Слово надо держать.</i>",
                            reply_markup=b.as_markup(),
                            parse_mode="HTML"
                        )
                    except Exception:
                        pass

        await session.commit()


async def update_challenge_progress(bot) -> None:
    """Ежедневно обновляет прогресс участников в привязанных привычках."""
    from app.database.models import ChallengeParticipant, PublicChallenge, HabitLog
    from app.services.gamification import award_xp
    today     = date_type.today()
    yesterday = today - timedelta(days=1)

    async with async_session_factory() as session:
        # Активные участники с привязанной привычкой
        parts_r = await session.execute(
            select(ChallengeParticipant, PublicChallenge)
            .join(PublicChallenge, PublicChallenge.id == ChallengeParticipant.challenge_id)
            .where(
                ChallengeParticipant.is_done  == False,
                ChallengeParticipant.habit_id.isnot(None),
                PublicChallenge.ends_at       >= today,
            )
        )
        rows = list(parts_r.all())

        for part, ch in rows:
            if ch.metric != "days":
                continue
            log_r = await session.execute(
                select(HabitLog).where(
                    HabitLog.habit_id  == part.habit_id,
                    HabitLog.date      == yesterday,
                    HabitLog.completed == True,
                )
            )
            if log_r.scalar_one_or_none():
                part.progress += 1
                if part.progress >= ch.target:
                    part.is_done = True
                    # Победитель — XP бонус ×2
                    user_r = await session.execute(
                        select(User).where(User.id == part.user_id)
                    )
                    user = user_r.scalar_one_or_none()
                    if user:
                        await award_xp(session, user, 100, "challenge_won")
                        try:
                            await bot.send_message(
                                user.telegram_id,
                                f"🏆 <b>Ты завершил челлендж «{ch.title}»!</b>\n\n"
                                f"+100 XP за победу! 🎉",
                                parse_mode="HTML"
                            )
                        except Exception:
                            pass

        await session.commit()


async def send_weekly_ghost(bot) -> None:
    """Каждое воскресенье рассылает «Призрак прошлого» всем активным пользователям."""
    from app.handlers.ghost import send_ghost_to_user
    async with async_session_factory() as session:
        users_r = await session.execute(
            select(User).where(
                User.notify_weekly == True,
                User.is_banned     == False,
            )
        )
        users = list(users_r.scalars())

    for user in users:
        await send_ghost_to_user(bot, user)
        import asyncio; await asyncio.sleep(0.05)  # не флудим