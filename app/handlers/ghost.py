"""
ghost.py — 👻 Призрак прошлого

Раз в неделю (воскресенье) бот показывает что пользователь делал
ровно месяц назад в этот же день и спрашивает: «Ты стал лучше?»

Также доступно вручную: /ghost или кнопка в статистике.

Сравнивает:
- Привычки: сколько выполнено сегодня vs месяц назад
- Стрики: текущие vs прошлые
- Задачи: выполнено за неделю vs месяц назад
- Настроение: среднее за 7 дней vs 30 дней назад
- XP: набрано за неделю vs аналогичный период прошлого месяца
"""
from datetime import date as date_type, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select

from app.database.models import DailyStats, Habit, HabitLog, MoodLog, Task, User
from app.database.session import async_session_factory

router = Router()


# ─── Клавиатура ──────────────────────────────────────────────────────────────

def kb_ghost(show_reflect: bool = True):
    b = InlineKeyboardBuilder()
    if show_reflect:
        b.button(text="💪 Стал лучше!",    callback_data="ghost:better")
        b.button(text="😔 Надо подтянуть", callback_data="ghost:worse")
    b.button(text="📊 Статистика",         callback_data="menu:stats")
    b.button(text="◀️ Меню",              callback_data="back:main")
    b.adjust(2, 1, 1) if show_reflect else b.adjust(1, 1)
    return b.as_markup()


# ─── Команда ─────────────────────────────────────────────────────────────────

@router.message(Command("ghost"))
async def cmd_ghost(message: Message) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await message.answer("Сначала /start"); return
        text, has_data = await _build_ghost_text(session, user)
    await message.answer(text, reply_markup=kb_ghost(has_data), parse_mode="HTML")


@router.callback_query(F.data == "menu:ghost")
async def menu_ghost(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        text, has_data = await _build_ghost_text(session, user)
    await callback.message.edit_text(text, reply_markup=kb_ghost(has_data), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "ghost:better")
async def ghost_better(callback: CallbackQuery) -> None:
    from app.services.gamification import award_xp
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if user:
            await award_xp(session, user, 15, "ghost_reflection")

    responses = [
        "🔥 Отличный настрой! +15 XP за честность с собой.",
        "💪 Прогресс — это серия маленьких побед. Продолжай!",
        "🚀 Месяц назад ты был слабее. Через месяц будешь сильнее сегодняшнего.",
    ]
    import random
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Меню", callback_data="back:main")
    await callback.message.edit_text(
        random.choice(responses),
        reply_markup=b.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data == "ghost:worse")
async def ghost_worse(callback: CallbackQuery) -> None:
    b = InlineKeyboardBuilder()
    b.button(text="🎯 Добавить цель",     callback_data="menu:goals")
    b.button(text="🛡 Анти-прокрастинация", callback_data="menu:habits")
    b.button(text="◀️ Меню",             callback_data="back:main")
    b.adjust(1)
    await callback.message.edit_text(
        "😤 Хорошо что замечаешь это.\n\n"
        "Честность с собой — первый шаг к изменению.\n\n"
        "Что конкретно хочешь подтянуть?",
        reply_markup=b.as_markup()
    )
    await callback.answer()


# ─── Основная логика ─────────────────────────────────────────────────────────

async def _build_ghost_text(session, user: User) -> tuple[str, bool]:
    today      = date_type.today()
    month_ago  = today - timedelta(days=30)
    week_ago   = today - timedelta(days=6)
    month_week = month_ago - timedelta(days=6)   # неделя месяц назад

    # ── Привычки сегодня vs месяц назад ─────────────────────
    habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    habits = list(habits_r.scalars())
    habit_ids = [h.id for h in habits]

    # Выполнено сегодня
    today_done_r = await session.execute(
        select(func.count(HabitLog.id)).where(
            HabitLog.habit_id.in_(habit_ids),
            HabitLog.date      == today,
            HabitLog.completed == True,
        )
    ) if habit_ids else None
    today_done = today_done_r.scalar() if today_done_r else 0

    # Выполнено месяц назад в этот же день
    past_done_r = await session.execute(
        select(func.count(HabitLog.id)).where(
            HabitLog.habit_id.in_(habit_ids),
            HabitLog.date      == month_ago,
            HabitLog.completed == True,
        )
    ) if habit_ids else None
    past_done = past_done_r.scalar() if past_done_r else 0

    # ── Выполнение за 7 дней сейчас vs 7 дней месяц назад ──
    week_done_r = await session.execute(
        select(func.count(HabitLog.id)).where(
            HabitLog.habit_id.in_(habit_ids),
            HabitLog.date      >= week_ago,
            HabitLog.date      <= today,
            HabitLog.completed == True,
        )
    ) if habit_ids else None
    week_done = week_done_r.scalar() if week_done_r else 0

    past_week_r = await session.execute(
        select(func.count(HabitLog.id)).where(
            HabitLog.habit_id.in_(habit_ids),
            HabitLog.date      >= month_week,
            HabitLog.date      <= month_ago,
            HabitLog.completed == True,
        )
    ) if habit_ids else None
    past_week = past_week_r.scalar() if past_week_r else 0

    # ── Лучший стрик сейчас vs был ──────────────────────────
    cur_streak  = max((h.streak_current or 0) for h in habits) if habits else 0
    best_streak = max((h.streak_best or 0)    for h in habits) if habits else 0

    # ── Задачи за неделю vs месяц назад ─────────────────────
    tasks_r = await session.execute(
        select(func.count(Task.id)).where(
            Task.user_id     == user.id,
            Task.is_done     == True,
            Task.deadline    >= week_ago,
            Task.deadline    <= today,
        )
    )
    tasks_week = tasks_r.scalar() or 0

    tasks_past_r = await session.execute(
        select(func.count(Task.id)).where(
            Task.user_id  == user.id,
            Task.is_done  == True,
            Task.deadline >= month_week,
            Task.deadline <= month_ago,
        )
    )
    tasks_past = tasks_past_r.scalar() or 0

    # ── Настроение ───────────────────────────────────────────
    mood_r = await session.execute(
        select(func.avg(MoodLog.mood)).where(
            MoodLog.user_id == user.id,
            MoodLog.date    >= week_ago,
        )
    )
    mood_now  = round(float(mood_r.scalar() or 0), 1)

    mood_past_r = await session.execute(
        select(func.avg(MoodLog.mood)).where(
            MoodLog.user_id == user.id,
            MoodLog.date    >= month_week,
            MoodLog.date    <= month_ago,
        )
    )
    mood_past = round(float(mood_past_r.scalar() or 0), 1)

    # ── Нет данных за прошлый период ─────────────────────────
    has_past_data = (past_done > 0 or past_week > 0 or tasks_past > 0 or mood_past > 0)

    if not has_past_data and not habits:
        return (
            "👻 <b>Призрак прошлого</b>\n\n"
            "Данных за прошлый месяц пока нет.\n"
            "Возвращайся через 30 дней — я покажу как ты изменился!",
            False
        )

    # ── Строим сравнение ─────────────────────────────────────
    def arrow(now, past):
        if past == 0 and now > 0: return "🆕"
        if now > past:   return "📈"
        if now < past:   return "📉"
        return "↔️"

    def fmt_cmp(label, now, past, unit=""):
        a = arrow(now, past)
        diff = now - past
        diff_str = f"+{diff}" if diff > 0 else str(diff)
        return f"{a} {label}: <b>{now}{unit}</b> vs {past}{unit} месяц назад ({diff_str})"

    lines = [
        f"👻 <b>Призрак прошлого</b>",
        f"<i>{month_ago.strftime('%d.%m.%Y')} — что происходило месяц назад?</i>\n",
    ]

    if habits:
        lines.append("📅 <b>Сегодня vs месяц назад:</b>")
        lines.append(fmt_cmp("Привычек выполнено сегодня", today_done, past_done))
        lines.append(fmt_cmp("За неделю", week_done, past_week, " раз"))
        lines.append(f"🔥 Текущий стрик: <b>{cur_streak} дн.</b> (рекорд: {best_streak})")
        lines.append("")

    if tasks_week or tasks_past:
        lines.append("✅ <b>Задачи:</b>")
        lines.append(fmt_cmp("Задач за неделю", tasks_week, tasks_past))
        lines.append("")

    if mood_now or mood_past:
        lines.append("😊 <b>Настроение:</b>")
        lines.append(fmt_cmp("Среднее за 7 дней", mood_now, mood_past, "/5"))
        lines.append("")

    # Вердикт
    score = 0
    if today_done >= past_done:  score += 1
    if week_done  >= past_week:  score += 1
    if tasks_week >= tasks_past: score += 1
    if mood_now   >= mood_past:  score += 1

    if score >= 3:
        verdict = "🏆 <b>Ты стал лучше!</b> Прогресс очевиден."
    elif score == 2:
        verdict = "⚡️ <b>Смешанный результат.</b> Есть что улучшить."
    else:
        verdict = "😤 <b>Месяц назад было лучше.</b> Время исправлять это."

    lines.append(verdict)
    lines.append("\n<i>Каким ты будешь через ещё один месяц?</i>")

    return "\n".join(lines), True


# ─── Рассылка призрака (вызывается из jobs.py по воскресеньям) ───────────────

async def send_ghost_to_user(bot, user: User) -> None:
    """Отправляет еженедельный призрак пользователю."""
    try:
        async with async_session_factory() as session:
            text, has_data = await _build_ghost_text(session, user)
            if not has_data:
                return
        b = InlineKeyboardBuilder()
        b.button(text="💪 Стал лучше!",    callback_data="ghost:better")
        b.button(text="😔 Надо подтянуть", callback_data="ghost:worse")
        b.adjust(2)
        await bot.send_message(
            user.telegram_id, text,
            reply_markup=b.as_markup(),
            parse_mode="HTML"
        )
    except Exception:
        pass