"""
stats.py — Статистика 3.0 с matplotlib-графиками

Режимы:
- 📅 Сегодня   → донат-карточки (привычки / задачи / фокус / discipline)
- 📆 Неделя    → бары по дням + сравнение с прошлой неделей
- 🗓 Месяц     → тепловая карта в стиле GitHub
- 💎 Скор      → линейный график discipline score за 30 дней
- 🏆 Рекорды   → текстовый экран (без графика)

Каждый режим отправляет PNG-фото + краткий текст под ним.
"""
import asyncio
import io
from datetime import date as date_type, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select

from app.database.models import (
    DailyStats, FocusSession, Goal, Habit, HabitLog, Task, User
)
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()


# ─── Клавиатуры ───────────────────────────────────────────────────────────────

def kb_stats_period() -> any:
    b = InlineKeyboardBuilder()
    b.button(text="📅 Сегодня",  callback_data="stats:day")
    b.button(text="📆 Неделя",   callback_data="stats:week")
    b.button(text="🗓 Месяц",    callback_data="stats:month")
    b.button(text="💎 Скор",     callback_data="stats:score")
    b.button(text="🏆 Рекорды",  callback_data="stats:records")
    b.button(text="◀️ Назад",    callback_data="back:main")
    b.adjust(2, 2, 1, 1)
    return b.as_markup()


# ─── Точки входа ──────────────────────────────────────────────────────────────

@router.message(Command("stats"))
async def cmd_stats(message: Message) -> None:
    await message.answer(
        "📊 <b>Статистика</b>\n\nВыбери период:",
        reply_markup=kb_stats_period(), parse_mode="HTML"
    )


@router.callback_query(F.data == "menu:stats")
async def menu_stats(callback: CallbackQuery) -> None:
    await callback.message.edit_text(
        "📊 <b>Статистика</b>\n\nВыбери период:",
        reply_markup=kb_stats_period(), parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("stats:"))
async def show_stats(callback: CallbackQuery) -> None:
    period = callback.data.split(":")[1]
    today  = date_type.today()

    await callback.answer()
    # Показываем лоадер
    await callback.message.edit_text(
        "📊 Генерирую график...", reply_markup=None
    )

    async with async_session_factory() as session:
        r = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = r.scalar_one_or_none()
        if not user:
            await callback.message.edit_text(
                "Сначала /start", reply_markup=kb_stats_period()
            )
            return

        if period == "day":
            await _send_day(callback, session, user, today)
        elif period == "week":
            await _send_week(callback, session, user, today)
        elif period == "month":
            await _send_month(callback, session, user, today)
        elif period == "score":
            await _send_score(callback, session, user, today)
        elif period == "records":
            await _send_records(callback, session, user)
        else:
            await callback.message.edit_text(
                "Неизвестный период", reply_markup=kb_stats_period()
            )


# ─── СЕГОДНЯ ─────────────────────────────────────────────────────────────────

async def _send_day(callback: CallbackQuery, session, user: User, today: date_type) -> None:
    from app.services.charts_service import today_summary_card

    stats   = await _get_daily(session, user.id, today)
    done_h  = stats.completed_habits if stats else 0
    skip_h  = stats.skipped_habits   if stats else 0
    done_t  = stats.completed_tasks  if stats else 0
    focus_m = stats.focus_minutes    if stats else 0
    disc    = user.discipline_score  or 50

    total_h = done_h + skip_h
    pct     = round(done_h / total_h * 100) if total_h > 0 else 0

    # Генерируем PNG в отдельном потоке
    buf: io.BytesIO = await asyncio.get_event_loop().run_in_executor(
        None,
        today_summary_card,
        done_h, total_h, done_t, focus_m, disc,
        user.name or ""
    )

    # Топ-привычки текстом
    habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        .order_by(Habit.streak_current.desc()).limit(5)
    )
    habits = list(habits_r.scalars().all())

    habit_lines = []
    for h in habits:
        fire = f"🔥{h.streak_current}" if h.streak_current > 0 else "  "
        habit_lines.append(f"{fire} {h.action}")

    caption = (
        f"📅 <b>Сегодня, {today.strftime('%d.%m.%Y')}</b>\n\n"
        f"🔥 Привычки: {done_h}/{total_h} ({pct}%)\n"
        f"✅ Задачи: {done_t}  |  ⏱ Фокус: {focus_m} мин\n"
        f"💎 Discipline: {disc}/100\n"
    )
    if habit_lines:
        caption += "\n🏅 <b>Активные привычки:</b>\n" + "\n".join(habit_lines)
    caption += "\n\n" + _motivate(pct)

    await _send_chart(callback, buf, caption)


# ─── НЕДЕЛЯ ──────────────────────────────────────────────────────────────────

async def _send_week(callback: CallbackQuery, session, user: User, today: date_type) -> None:
    from app.services.charts_service import week_habits_bar, week_comparison_bars

    date_from  = today - timedelta(days=6)
    date_from2 = today - timedelta(days=13)

    curr = await _sum_period(session, user.id, date_from, today)
    prev = await _sum_period(session, user.id, date_from2, date_from - timedelta(days=1))

    done_h  = curr["done_h"]; skip_h = curr["skip_h"]
    done_t  = curr["done_t"]; focus_m = curr["focus_m"]
    total_h = done_h + skip_h
    pct     = round(done_h / total_h * 100) if total_h > 0 else 0

    prev_h   = prev["done_h"] + prev["skip_h"]
    prev_pct = round(prev["done_h"] / prev_h * 100) if prev_h > 0 else 0
    trend    = pct - prev_pct

    # Данные по дням для графика
    day_pcts   = await _week_by_days(session, user.id, today)
    today_idx  = today.weekday()   # 0=пн … 6=вс

    # Генерируем 2 графика параллельно
    loop = asyncio.get_event_loop()
    buf_bars = await loop.run_in_executor(
        None, week_habits_bar, day_pcts, today_idx, user.name or ""
    )
    buf_cmp = await loop.run_in_executor(
        None, week_comparison_bars,
        pct, prev_pct, done_t, prev["done_t"], focus_m, prev["focus_m"],
        user.name or ""
    )

    trend_s = f"▲ +{trend}%" if trend > 0 else (f"▼ {trend}%" if trend < 0 else "→ 0%")

    # Топ-3 стрика
    top_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        .order_by(Habit.streak_current.desc()).limit(3)
    )
    top = list(top_r.scalars().all())
    medals = ["🥇", "🥈", "🥉"]
    top_lines = [f"{medals[i]} {h.action} — 🔥{h.streak_current} дн." for i, h in enumerate(top)]

    caption_bars = (
        f"📆 <b>Неделя</b>  {date_from.strftime('%d.%m')}–{today.strftime('%d.%m')}\n\n"
        f"🔥 Привычки: {done_h}/{total_h} ({pct}%)\n"
        f"Vs прошлой: {trend_s}\n\n"
        + ("\n".join(top_lines) if top_lines else "")
    )
    caption_cmp = (
        f"📊 <b>Сравнение с прошлой неделей</b>\n\n"
        f"✅ Задачи: {done_t}  (было {prev['done_t']})\n"
        f"⏱ Фокус: {focus_m} мин  (было {prev['focus_m']} мин)\n\n"
        + _motivate(pct)
    )

    chat_id = callback.message.chat.id
    # Удаляем лоадер
    await callback.message.delete()
    # Отправляем оба графика
    await callback.bot.send_photo(
        chat_id,
        photo=BufferedInputFile(buf_bars.read(), filename="week_bars.png"),
        caption=caption_bars, parse_mode="HTML"
    )
    await callback.bot.send_photo(
        chat_id,
        photo=BufferedInputFile(buf_cmp.read(), filename="week_cmp.png"),
        caption=caption_cmp, parse_mode="HTML",
        reply_markup=kb_stats_period()
    )
    return


# ─── МЕСЯЦ ───────────────────────────────────────────────────────────────────

async def _send_month(callback: CallbackQuery, session, user: User, today: date_type) -> None:
    from app.services.charts_service import month_heatmap

    date_from   = today.replace(day=1)
    days_passed = (today - date_from).days + 1

    curr    = await _sum_period(session, user.id, date_from, today)
    done_h  = curr["done_h"]; skip_h = curr["skip_h"]
    done_t  = curr["done_t"]; focus_m = curr["focus_m"]
    total_h = done_h + skip_h
    pct     = round(done_h / total_h * 100) if total_h > 0 else 0

    # Собираем % по дням для heatmap
    daily_pcts: dict[date_type, int] = {}
    d = date_from
    while d <= today:
        st = await _get_daily(session, user.id, d)
        if st:
            tot = (st.completed_habits or 0) + (st.skipped_habits or 0)
            daily_pcts[d] = round(st.completed_habits / tot * 100) if tot > 0 else 0
        d += timedelta(days=1)

    # Фокус-сессии и цели
    focus_cnt_r = await session.execute(
        select(func.count(FocusSession.id)).where(
            FocusSession.user_id  == user.id,
            FocusSession.completed == True,
            func.date(FocusSession.timestamp) >= date_from,
        )
    )
    focus_cnt = focus_cnt_r.scalar() or 0

    goals_r = await session.execute(
        select(func.count(Goal.id))
        .where(Goal.user_id == user.id, Goal.is_achieved == True)
    )
    goals_done = goals_r.scalar() or 0

    buf = await asyncio.get_event_loop().run_in_executor(
        None, month_heatmap, daily_pcts, today, user.name or ""
    )

    caption = (
        f"🗓 <b>{today.strftime('%B %Y')}</b>  ({days_passed} дней)\n\n"
        f"🔥 Привычки: {done_h}/{total_h} ({pct}%)\n"
        f"✅ Задачи: {done_t}  |  ⏱ Фокус: {focus_m} мин ({focus_cnt} сессий)\n"
        f"🎯 Целей закрыто: {goals_done}\n"
        f"💎 Discipline: {user.discipline_score or 50}/100\n\n"
        + _motivate(pct)
    )

    await _send_chart(callback, buf, caption)


# ─── DISCIPLINE SCORE ─────────────────────────────────────────────────────────

async def _send_score(callback: CallbackQuery, session, user: User, today: date_type) -> None:
    from app.services.charts_service import discipline_line

    # Собираем discipline_score по дням из DailyStats.
    # discipline_score пересчитывается в найтли-чеке и хранится только
    # в User. Для истории берём completed_habits/total как прокси-метрику.
    scores: list[tuple[date_type, int]] = []
    for i in range(29, -1, -1):
        d  = today - timedelta(days=i)
        st = await _get_daily(session, user.id, d)
        if st:
            tot = (st.completed_habits or 0) + (st.skipped_habits or 0)
            pct = round(st.completed_habits / tot * 100) if tot > 0 else 0
            # Приближение: discipline = (pct * 0.7 + focus_boost * 0.3)
            focus_boost = min((st.focus_minutes or 0) / 60 * 20, 30)
            score = min(round(pct * 0.7 + focus_boost), 100)
            scores.append((d, score))

    current = user.discipline_score or 50

    buf = await asyncio.get_event_loop().run_in_executor(
        None, discipline_line, scores, current, user.name or ""
    )

    # Категория
    if current >= 85:   cat = "🌟 Элита — ты в топ-форме!"
    elif current >= 70: cat = "💪 Высокий уровень — продолжай!"
    elif current >= 50: cat = "📈 Средний — есть куда расти."
    else:               cat = "⚡️ Низкий — время встряхнуться!"

    caption = (
        f"💎 <b>Discipline Score: {current}/100</b>\n\n"
        f"{cat}\n\n"
        f"<i>График показывает динамику за последние 30 дней</i>"
    )
    await _send_chart(callback, buf, caption)


# ─── РЕКОРДЫ ─────────────────────────────────────────────────────────────────

async def _send_records(callback: CallbackQuery, session, user: User) -> None:
    best_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id)
        .order_by(Habit.streak_total.desc()).limit(1)
    )
    best_habit = best_r.scalar_one_or_none()

    max_tasks_r = await session.execute(
        select(func.max(DailyStats.completed_tasks))
        .where(DailyStats.user_id == user.id)
    )
    max_tasks = max_tasks_r.scalar() or 0

    max_focus_r = await session.execute(
        select(func.max(DailyStats.focus_minutes))
        .where(DailyStats.user_id == user.id)
    )
    max_focus = max_focus_r.scalar() or 0

    total_tasks_r = await session.execute(
        select(func.count(Task.id))
        .where(Task.user_id == user.id, Task.is_done == True)
    )
    total_tasks = total_tasks_r.scalar() or 0

    total_focus_r = await session.execute(
        select(func.sum(DailyStats.focus_minutes))
        .where(DailyStats.user_id == user.id)
    )
    total_focus = total_focus_r.scalar() or 0

    goals_r = await session.execute(
        select(func.count(Goal.id))
        .where(Goal.user_id == user.id, Goal.is_achieved == True)
    )
    goals_done = goals_r.scalar() or 0

    disc    = user.discipline_score or 50
    disc_b  = _progress_bar(disc)

    if total_tasks >= 100: medal = "🌟 100+ задач — ты машина!"
    elif total_focus >= 3000: medal = f"🧠 {round(total_focus/60)}ч фокуса — уважение!"
    elif goals_done >= 5: medal = f"🎯 {goals_done} целей — продолжай!"
    else: medal = "💪 Продолжай — рекорды впереди!"

    text = (
        "🏆 <b>Личные рекорды</b>\n\n"
        + (f"🔥 Лучший стрик: <b>{best_habit.action}</b> — {best_habit.streak_total} дн.\n"
           if best_habit else "🔥 Стрик: нет данных\n")
        + f"✅ Задач за день (макс): <b>{max_tasks}</b>\n"
        + f"✅ Задач всего: <b>{total_tasks}</b>\n"
        + f"⏱ Фокус за день (макс): <b>{max_focus} мин</b>\n"
        + f"⏱ Фокус всего: <b>{total_focus} мин</b> ({round(total_focus/60)} ч)\n"
        + f"🎯 Целей закрыто: <b>{goals_done}</b>\n\n"
        + f"💎 Discipline: <b>{disc}/100</b>\n"
        + f"<code>{disc_b}</code>\n\n"
        + medal
    )

    await callback.message.edit_text(text, reply_markup=kb_stats_period(), parse_mode="HTML")


# ─── Утилиты ─────────────────────────────────────────────────────────────────

async def _send_chart(callback: CallbackQuery, buf: io.BytesIO, caption: str) -> None:
    """Удаляет лоадер-сообщение и отправляет фото с подписью."""
    chat_id = callback.message.chat.id
    await callback.message.delete()
    await callback.bot.send_photo(
        chat_id,
        photo=BufferedInputFile(buf.read(), filename="chart.png"),
        caption=caption,
        parse_mode="HTML",
        reply_markup=kb_stats_period()
    )


async def _get_daily(session, user_id: int, day: date_type):
    r = await session.execute(
        select(DailyStats).where(
            DailyStats.user_id == user_id, DailyStats.date == day
        )
    )
    return r.scalar_one_or_none()


async def _sum_period(session, user_id: int, date_from: date_type, date_to: date_type) -> dict:
    r = await session.execute(
        select(
            func.coalesce(func.sum(DailyStats.completed_habits), 0).label("done_h"),
            func.coalesce(func.sum(DailyStats.skipped_habits),   0).label("skip_h"),
            func.coalesce(func.sum(DailyStats.completed_tasks),  0).label("done_t"),
            func.coalesce(func.sum(DailyStats.skipped_tasks),    0).label("skip_t"),
            func.coalesce(func.sum(DailyStats.focus_minutes),    0).label("focus_m"),
        ).where(
            DailyStats.user_id == user_id,
            DailyStats.date    >= date_from,
            DailyStats.date    <= date_to,
        )
    )
    row = r.one()
    return {
        "done_h": row.done_h, "skip_h": row.skip_h,
        "done_t": row.done_t, "skip_t": row.skip_t,
        "focus_m": row.focus_m,
    }


async def _week_by_days(session, user_id: int, today: date_type) -> list[int]:
    result = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        st  = await _get_daily(session, user_id, day)
        if st:
            total = (st.completed_habits or 0) + (st.skipped_habits or 0)
            pct   = round(st.completed_habits / total * 100) if total > 0 else 0
        else:
            pct = 0
        result.append(pct)
    return result


def _progress_bar(pct: int, width: int = 20) -> str:
    filled = round(pct / 100 * width)
    return "█" * filled + "░" * (width - filled)


def _motivate(pct: int) -> str:
    if pct >= 90:  return "🌟 Превосходно! Ты на пике формы!"
    elif pct >= 70: return "💪 Отличная работа — продолжай!"
    elif pct >= 50: return "📈 Неплохо, но потенциал выше!"
    elif pct > 0:   return "⚡️ Включайся — ты можешь лучше!"
    else:           return "🎯 Начни сегодня — первый шаг самый важный."