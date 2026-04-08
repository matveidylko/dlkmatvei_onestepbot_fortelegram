"""
reminder_service.py
Логика Smart-привычки и планирования напоминаний через APScheduler.

Схема пушей (из project.txt):
  skip_count == 1  → мягкий пуш
  skip_count == 2  → жёсткий пуш
  skip_count >= 3  → реанимация (персональный тон из профиля)
"""
import logging
from datetime import datetime

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.config import settings
from app.database.models import Habit, Task, Event, User, UserStyle
from app.database.session import async_session_factory
from app.services.habit_service import mark_habit_skipped

logger = logging.getLogger(__name__)

# ─── Тексты пушей ─────────────────────────────────────────────────────────────

PUSH_SOFT = {
    UserStyle.soft:    "Эй, не забудь про «{habit}» сегодня 🙂 Один день пропустить — не страшно, но лучше не привыкать.",
    UserStyle.neutral: "Напоминаю: «{habit}» ещё не выполнено сегодня.",
    UserStyle.hard:    "«{habit}» — не сделано. Ещё есть время, используй его.",
}

PUSH_HARD = {
    UserStyle.soft:    "Уже второй день без «{habit}» 😟 Серия прервана. Давай не дадим ей умереть!",
    UserStyle.neutral: "2 дня подряд без «{habit}». Серия сброшена. Возвращайся.",
    UserStyle.hard:    "2 дня — это уже откат. «{habit}» ждёт. Хватит откладывать.",
}

PUSH_REVIVE = {
    UserStyle.soft:    "Прошло {days} дней без «{habit}» 💔 Я не сдаюсь на тебя. Начни сегодня — хотя бы 5 минут.",
    UserStyle.neutral: "{days} дней пропуска «{habit}». Пора вернуться — маленький шаг лучше нуля.",
    UserStyle.hard:    "{days} дней — это уже привычка НЕ делать. «{habit}». Сегодня. Без отговорок.",
}


def _get_push_text(habit: Habit, style: UserStyle) -> str:
    skip = habit.skip_count
    if skip == 1:
        tmpl = PUSH_SOFT.get(style, PUSH_SOFT[UserStyle.neutral])
    elif skip == 2:
        tmpl = PUSH_HARD.get(style, PUSH_HARD[UserStyle.neutral])
    else:
        tmpl = PUSH_REVIVE.get(style, PUSH_REVIVE[UserStyle.neutral])
    return tmpl.format(habit=habit.action, days=skip)


# ─── Scheduler factory ────────────────────────────────────────────────────────

def create_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="Europe/Moscow")
    return scheduler

# ─── Регистрация напоминаний для пользователя ─────────────────────────────────

def schedule_habit_reminder(scheduler: AsyncIOScheduler, bot: Bot, habit: Habit, user: User) -> None:
    """Добавляет задачу напоминания для привычки в scheduler."""
    if not habit.remind_at:
        return

    hour, minute = map(int, habit.remind_at.split(":"))
    days = habit.repeat_days.split(",") if habit.repeat_days else None

    # Маппинг ru-кодов в apscheduler day_of_week
    day_map = {"mon": "mon", "tue": "tue", "wed": "wed", "thu": "thu",
               "fri": "fri", "sat": "sat", "sun": "sun"}
    dow = ",".join(day_map[d] for d in days if d in day_map) if days else "mon-sun"

    job_id = f"habit_remind_{habit.id}"
    scheduler.add_job(
        _send_habit_reminder,
        trigger="cron",
        hour=hour,
        minute=minute,
        day_of_week=dow,
        id=job_id,
        replace_existing=True,
        args=[bot, habit.id, user.telegram_id],
    )
    logger.info(f"Scheduled habit reminder: {job_id} at {habit.remind_at}")


def schedule_task_reminder(scheduler: AsyncIOScheduler, bot: Bot, task, user: User) -> None:
    """Добавляет одноразовое напоминание для задачи."""
    if not task.remind_at:
        return

    hour, minute = map(int, task.remind_at.split(":"))
    now = datetime.now()
    run_date = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if run_date <= now:
        return  # уже прошло сегодня

    job_id = f"task_remind_{task.id}"
    scheduler.add_job(
        _send_task_reminder,
        trigger="date",
        run_date=run_date,
        id=job_id,
        replace_existing=True,
        args=[bot, task.id, user.telegram_id],
    )
    logger.info(f"Scheduled task reminder: {job_id} at {task.remind_at}")


def schedule_event_reminder(scheduler: AsyncIOScheduler, bot: Bot, event, user: User) -> None:
    """Добавляет напоминание для события (разовое или повторяющееся)."""
    if not event.remind_at:
        return

    hour, minute = map(int, event.remind_at.split(":"))
    days = event.repeat_days.split(",") if event.repeat_days else None
    job_id = f"event_remind_{event.id}"

    if days:
        day_map = {"mon": "mon", "tue": "tue", "wed": "wed", "thu": "thu",
                   "fri": "fri", "sat": "sat", "sun": "sun"}
        dow = ",".join(day_map[d] for d in days if d in day_map)
        scheduler.add_job(
            _send_event_reminder,
            trigger="cron",
            hour=hour, minute=minute,
            day_of_week=dow,
            id=job_id, replace_existing=True,
            args=[bot, event.id, user.telegram_id],
        )
    else:
        now = datetime.now()
        run_date = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if run_date > now:
            scheduler.add_job(
                _send_event_reminder,
                trigger="date",
                run_date=run_date,
                id=job_id, replace_existing=True,
                args=[bot, event.id, user.telegram_id],
            )


# ─── Ночной job — обработка пропусков (23:59) ─────────────────────────────────

def schedule_nightly_check(scheduler: AsyncIOScheduler, bot: Bot) -> None:
    """Запускается каждую ночь — фиксирует пропуски и шлёт smart-пуши."""
    scheduler.add_job(
        _nightly_habit_check,
        trigger="cron",
        hour=23, minute=59,
        id="nightly_habit_check",
        replace_existing=True,
        args=[bot],
    )
    logger.info("Scheduled nightly habit check at 23:59")


# ─── Дневной отчёт (20:00) ────────────────────────────────────────────────────

def schedule_daily_report(scheduler: AsyncIOScheduler, bot: Bot) -> None:
    scheduler.add_job(
        _send_daily_reports,
        trigger="cron",
        hour=20, minute=0,
        id="daily_report",
        replace_existing=True,
        args=[bot],
    )
    logger.info("Scheduled daily report at 20:00")


# ─── Async job functions ──────────────────────────────────────────────────────

async def _send_habit_reminder(bot: Bot, habit_id: int, telegram_id: int) -> None:
    async with async_session_factory() as session:
        result = await session.execute(select(Habit).where(Habit.id == habit_id))
        habit = result.scalar_one_or_none()
        if not habit or not habit.is_active:
            return
        user_result = await session.execute(select(User).where(User.telegram_id == telegram_id))
        user = user_result.scalar_one_or_none()

    if habit and user:
        from app.keyboards.habits_kb import kb_habit_actions
        await bot.send_message(
            telegram_id,
            f"⏰ Время для привычки!\n\n🔥 <b>{habit.action}</b>",
            reply_markup=kb_habit_actions(habit_id),
            parse_mode="HTML"
        )


async def _send_task_reminder(bot: Bot, task_id: int, telegram_id: int) -> None:
    from app.database.models import Task
    async with async_session_factory() as session:
        result = await session.execute(select(Task).where(Task.id == task_id))
        task = result.scalar_one_or_none()
    if task and not task.is_done:
        from app.keyboards.tasks_kb import kb_task_actions
        await bot.send_message(
            telegram_id,
            f"⏰ Напоминание о задаче:\n\n✅ <b>{task.action}</b>",
            reply_markup=kb_task_actions(task_id, False),
            parse_mode="HTML"
        )


async def _send_event_reminder(bot: Bot, event_id: int, telegram_id: int) -> None:
    from app.database.models import Event
    async with async_session_factory() as session:
        result = await session.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()
    if event and event.is_active:
        await bot.send_message(
            telegram_id,
            f"📅 Напоминание о событии:\n\n<b>{event.action}</b>",
            parse_mode="HTML"
        )


async def _nightly_habit_check(bot: Bot) -> None:
    """Фиксирует пропуски привычек и отправляет smart-пуши."""
    async with async_session_factory() as session:
        habits_result = await session.execute(
            select(Habit).where(Habit.is_active == True)
        )
        habits = list(habits_result.scalars().all())

        for habit in habits:
            updated = await mark_habit_skipped(session, habit.id)
            if updated and updated.skip_count >= 1:
                # Получаем стиль пользователя
                user_result = await session.execute(
                    select(User).where(User.id == habit.user_id)
                )
                user = user_result.scalar_one_or_none()
                if not user:
                    continue

                text = _get_push_text(updated, user.style)
                try:
                    await bot.send_message(user.telegram_id, text)
                except Exception as e:
                    logger.warning(f"Failed to send smart push to {user.telegram_id}: {e}")


async def _send_daily_reports(bot: Bot) -> None:
    """Отправляет дневной отчёт всем пользователям в 20:00."""
    from datetime import date as date_type
    from app.database.models import DailyStats

    async with async_session_factory() as session:
        users_result = await session.execute(select(User))
        users = list(users_result.scalars().all())

        today = date_type.today()

        for user in users:
            stats_result = await session.execute(
                select(DailyStats).where(
                    DailyStats.user_id == user.id,
                    DailyStats.date == today
                )
            )
            stats = stats_result.scalar_one_or_none()

            done_h = stats.completed_habits if stats else 0
            skip_h = stats.skipped_habits if stats else 0
            done_t = stats.completed_tasks if stats else 0
            skip_t = stats.skipped_tasks if stats else 0
            focus_m = stats.focus_minutes if stats else 0

            # Формируем отчёт
            text = (
                f"📊 <b>Дневной отчёт — {today.strftime('%d.%m.%Y')}</b>\n\n"
                f"🔥 Привычки: ✅ {done_h} / ❌ {skip_h}\n"
                f"✅ Задачи:   ✅ {done_t} / ❌ {skip_t}\n"
                f"⏱ Фокус:    {focus_m} мин\n"
            )

            if skip_h > 0 or skip_t > 0:
                text += "\n💡 Не всё сделано — попробуй фокус-сессию!"

            try:
                await bot.send_message(user.telegram_id, text, parse_mode="HTML")
            except Exception as e:
                logger.warning(f"Failed daily report to {user.telegram_id}: {e}")