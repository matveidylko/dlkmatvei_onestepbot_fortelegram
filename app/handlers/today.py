"""
today.py — Интерактивный план дня 2.0

Ключевые улучшения:
- Отмечать привычки и задачи прямо здесь, без перехода в разделы
- Кнопки [✅] рядом с каждым пунктом
- Оценка настроения (1–5) прямо из плана
- Заметка к дню в конце
- ИИ-мотивация на основе реальной статистики
"""
from datetime import date as date_type

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.config import settings
from app.database.models import (
    DailyNote, Event, Habit, HabitLog, MoodLog, Task, User
)
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()

WEEKDAY_MAP = {0:"mon",1:"tue",2:"wed",3:"thu",4:"fri",5:"sat",6:"sun"}

MOOD_EMOJIS = {1:"😞",2:"😕",3:"😐",4:"🙂",5:"😄"}
MOOD_LABELS = {1:"Плохо",2:"Так себе",3:"Нормально",4:"Хорошо",5:"Отлично"}


class TodayStates(StatesGroup):
    entering_note = State()


# ─── Клавиатура плана дня ────────────────────────────────────────────────────

def kb_today_interactive(
    habits: list,           # список (habit, done:bool)
    tasks: list,            # список (task, )
    overdue: list,
    mood_today: int | None,
    has_note: bool,
):
    b = InlineKeyboardBuilder()

    # Привычки — кнопка [✅] или [⬜] рядом
    for habit, done in habits[:8]:
        icon = "✅" if done else "⬜"
        streak = f" 🔥{habit.streak_current}" if habit.streak_current > 0 else ""
        label = f"{icon} {habit.action[:28]}{streak}"
        cb = f"today:habit_done:{habit.id}" if not done else f"today:habit_view:{habit.id}"
        b.button(text=label, callback_data=cb)

    # Задачи на сегодня
    for task in tasks[:6]:
        pmap = {1:"🔴",2:"🟡",3:"🟢"}
        p = pmap.get(task.priority,"⬜")
        b.button(
            text=f"{p} {task.action[:30]}",
            callback_data=f"today:task_done:{task.id}"
        )

    # Просроченные (только первые 3)
    for task in overdue[:3]:
        b.button(
            text=f"❗ {task.action[:28]} ({task.due_date.strftime('%d.%m')})",
            callback_data=f"today:task_done:{task.id}"
        )

    # Разделитель — настроение
    if mood_today:
        b.button(
            text=f"{MOOD_EMOJIS[mood_today]} Настроение: {MOOD_LABELS[mood_today]}",
            callback_data="today:mood_change"
        )
    else:
        b.button(text="😌 Оценить настроение", callback_data="today:mood_start")

    # Заметка дня
    if has_note:
        b.button(text="📝 Изменить заметку",   callback_data="today:note_edit")
    else:
        b.button(text="📝 Добавить заметку",   callback_data="today:note_start")

    # Нижние кнопки
    b.button(text="🧠 Умный план",    callback_data="today:smart_plan")
    b.button(text="➕ Задача",       callback_data="add_task")
    b.button(text="🔄 Обновить",     callback_data="menu:today")
    b.button(text="◀️ Меню",         callback_data="back:main")

    # adjust
    n_items = len(habits[:8]) + len(tasks[:6]) + len(overdue[:3])
    b.adjust(*([1] * n_items), 1, 1, 1, 2, 1)
    return b.as_markup()


def kb_mood():
    b = InlineKeyboardBuilder()
    for score in range(1, 6):
        b.button(
            text=f"{MOOD_EMOJIS[score]} {MOOD_LABELS[score]}",
            callback_data=f"today:mood_set:{score}"
        )
    b.button(text="◀️ Назад", callback_data="menu:today")
    b.adjust(2, 2, 1, 1)
    return b.as_markup()


# ─── Точки входа ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "menu:today")
async def menu_today(callback: CallbackQuery) -> None:
    text, kb = await _build_today(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


# ─── Отметить привычку прямо из плана ────────────────────────────────────────

@router.callback_query(F.data.startswith("today:habit_done:"))
async def today_habit_done(callback: CallbackQuery) -> None:
    from app.services.habit_service import mark_habit_done
    from app.services.achievements import check_and_award, format_achievement
    from app.services.stats_service import record_habit_done

    habit_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user   = user_r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        habit  = await mark_habit_done(session, habit_id, user.id)
        if habit:
            await record_habit_done(session, user.id)
            new_ach = await check_and_award(session, user, "habit_done", {"streak": habit.streak_current})
        else:
            new_ach = []

    await callback.answer(f"✅ {habit.action if habit else 'Выполнено'}! 🔥{habit.streak_current if habit else ''}")

    # Обновляем план
    text, kb = await _build_today(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")

    # Достижения
    for code in new_ach:
        from app.services.achievements import format_achievement
        if code != "__premium_granted__":
            await callback.message.answer(f"🎉 <b>Новое достижение!</b>\n{format_achievement(code)}", parse_mode="HTML")


@router.callback_query(F.data.startswith("today:habit_view:"))
async def today_habit_view(callback: CallbackQuery) -> None:
    await callback.answer("✅ Уже выполнено сегодня!", show_alert=False)


# ─── Отметить задачу прямо из плана ──────────────────────────────────────────

@router.callback_query(F.data.startswith("today:task_done:"))
async def today_task_done(callback: CallbackQuery) -> None:
    from app.services.task_service import mark_task_done

    task_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user   = user_r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        task   = await mark_task_done(session, task_id, user.id)

        # Если задача повторяющаяся — создаём следующую
        if task and task.recurring:
            await _spawn_next_recurring(session, task, user)

    await callback.answer(f"✅ Готово!")
    text, kb = await _build_today(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


# ─── Настроение ───────────────────────────────────────────────────────────────

@router.callback_query(F.data.in_({"today:mood_start", "today:mood_change"}))
async def today_mood_start(callback: CallbackQuery) -> None:
    await callback.message.edit_text(
        "😌 <b>Как твоё настроение сегодня?</b>\n\n"
        "Оцени день честно — это поможет найти паттерны:",
        reply_markup=kb_mood(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("today:mood_set:"))
async def today_mood_set(callback: CallbackQuery) -> None:
    score = int(callback.data.split(":")[2])
    today = date_type.today()

    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user   = user_r.scalar_one_or_none()
        if not user:
            await callback.answer(); return

        # Upsert: обновляем если уже есть
        existing_r = await session.execute(
            select(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date == today)
        )
        existing = existing_r.scalar_one_or_none()
        if existing:
            existing.mood = score
        else:
            session.add(MoodLog(user_id=user.id, date=today, mood=score))

        # Влияние на discipline_score (±2 в зависимости от настроения)
        delta = {1: -2, 2: -1, 3: 0, 4: 1, 5: 2}.get(score, 0)
        user.discipline_score = max(0, min(100, (user.discipline_score or 50) + delta))
        await session.commit()

        # Проверяем достижения настроения
        from app.services.achievements import check_and_award, format_achievement
        new_ach = await check_and_award(session, user, "mood_logged")

    await callback.answer(f"{MOOD_EMOJIS[score]} Сохранено!")
    for code in new_ach:
        if code != "__premium_granted__":
            await callback.message.answer(f"🎉 <b>Новое достижение!</b>\n{format_achievement(code)}", parse_mode="HTML")
    text, kb = await _build_today(callback.from_user.id)
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


# ─── Заметка к дню ────────────────────────────────────────────────────────────

@router.callback_query(F.data.in_({"today:note_start", "today:note_edit"}))
async def today_note_start(callback: CallbackQuery, state: FSMContext) -> None:
    today = date_type.today()
    existing_text = ""

    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user   = user_r.scalar_one_or_none()
        if user:
            note_r = await session.execute(
                select(DailyNote).where(DailyNote.user_id == user.id, DailyNote.date == today)
            )
            note = note_r.scalar_one_or_none()
            if note:
                existing_text = note.text

    prompt = "📝 <b>Заметка к сегодняшнему дню</b>\n\nНапиши что угодно — мысли, итоги, планы:"
    if existing_text:
        prompt += f"\n\n<i>Текущая заметка:</i>\n{existing_text}"

    await callback.message.edit_text(prompt, parse_mode="HTML")
    await state.set_state(TodayStates.entering_note)
    await callback.answer()


@router.message(TodayStates.entering_note)
async def today_note_input(message: Message, state: FSMContext) -> None:
    today = date_type.today()
    text  = message.text.strip()[:2000]

    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user   = user_r.scalar_one_or_none()
        if not user:
            await state.clear(); return

        note_r = await session.execute(
            select(DailyNote).where(DailyNote.user_id == user.id, DailyNote.date == today)
        )
        note = note_r.scalar_one_or_none()
        if note:
            note.text = text
        else:
            session.add(DailyNote(user_id=user.id, date=today, text=text))
        await session.commit()

        # Достижения дневника
        from app.services.achievements import check_and_award, format_achievement
        new_ach = await check_and_award(session, user, "diary_saved")
        for code in new_ach:
            if code != "__premium_granted__":
                await message.answer(f"🎉 <b>Новое достижение!</b>\n{format_achievement(code)}", parse_mode="HTML")

    await state.clear()
    await message.answer("📝 Заметка сохранена!", reply_markup=kb_main_menu())

    # Возвращаем план
    plan_text, plan_kb = await _build_today(message.from_user.id)
    await message.answer(plan_text, reply_markup=plan_kb, parse_mode="HTML")


# ─── Построение текста плана ─────────────────────────────────────────────────

async def _build_today(tg_id: int):
    today    = date_type.today()
    today_wd = WEEKDAY_MAP[today.weekday()]
    lines    = [f"📅 <b>Сегодня — {today.strftime('%d.%m.%Y')}</b>\n"]

    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == tg_id))
        user   = user_r.scalar_one_or_none()
        if not user:
            return "Сначала /start", kb_main_menu()

        # ── Привычки ──────────────────────────────────────────────────────────
        habits_r = await session.execute(
            select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        )
        all_habits = list(habits_r.scalars().all())

        today_habits = [
            h for h in all_habits
            if not h.repeat_days or today_wd in h.repeat_days.split(",")
        ]

        done_ids: set[int] = set()
        if today_habits:
            logs_r = await session.execute(
                select(HabitLog.habit_id).where(
                    HabitLog.habit_id.in_([h.id for h in today_habits]),
                    HabitLog.date      == today,
                    HabitLog.completed == True,
                )
            )
            done_ids = set(logs_r.scalars().all())

        habits_with_done = [(h, h.id in done_ids) for h in today_habits]
        done_count   = len(done_ids)
        total_habits = len(today_habits)

        if today_habits:
            pct = round(done_count / total_habits * 100)
            bar = "█" * round(pct / 10) + "░" * (10 - round(pct / 10))
            lines.append(f"🔥 <b>Привычки</b> {done_count}/{total_habits}  <code>{bar}</code> {pct}%")
        else:
            lines.append("🔥 <b>Привычки</b> — нет на сегодня")

        # ── Задачи ────────────────────────────────────────────────────────────
        tasks_r = await session.execute(
            select(Task).where(Task.user_id == user.id, Task.is_done == False, Task.due_date == today)
            .order_by(Task.priority.asc())
        )
        today_tasks = list(tasks_r.scalars().all())

        overdue_r = await session.execute(
            select(Task).where(Task.user_id == user.id, Task.is_done == False, Task.due_date < today)
            .order_by(Task.due_date.asc()).limit(5)
        )
        overdue = list(overdue_r.scalars().all())

        if today_tasks:
            lines.append(f"\n✅ <b>Задачи на сегодня</b> ({len(today_tasks)})")
        if overdue:
            lines.append(f"❗ <b>Просроченных:</b> {len(overdue)}")

        # ── События ───────────────────────────────────────────────────────────
        events_r = await session.execute(
            select(Event).where(Event.user_id == user.id, Event.is_active == True)
        )
        today_events = [
            e for e in events_r.scalars().all()
            if e.event_date == today or (e.repeat_days and today_wd in e.repeat_days.split(","))
        ]
        if today_events:
            lines.append(f"\n📅 <b>События</b>")
            for e in sorted(today_events, key=lambda x: x.event_time or ""):
                t = f" <i>{e.event_time}</i>" if e.event_time else ""
                lines.append(f"  📌 {e.action}{t}")

        # ── Настроение ────────────────────────────────────────────────────────
        mood_r = await session.execute(
            select(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date == today)
        )
        mood_today_obj = mood_r.scalar_one_or_none()
        mood_today     = mood_today_obj.mood if mood_today_obj else None

        if mood_today:
            lines.append(f"\n{MOOD_EMOJIS[mood_today]} Настроение: <b>{MOOD_LABELS[mood_today]}</b>")

        # ── Заметка ───────────────────────────────────────────────────────────
        note_r = await session.execute(
            select(DailyNote).where(DailyNote.user_id == user.id, DailyNote.date == today)
        )
        note_obj = note_r.scalar_one_or_none()
        has_note = note_obj is not None
        if note_obj:
            short = note_obj.text[:100] + ("…" if len(note_obj.text) > 100 else "")
            lines.append(f"\n📝 <i>{short}</i>")

        # ── ИИ-мотивация ──────────────────────────────────────────────────────
        if settings.GROQ_API_KEY:
            try:
                motivation = await _get_smart_motivation(
                    user, done_count, total_habits,
                    len(today_tasks), len(overdue), mood_today
                )
                lines.append(f"\n💬 <i>{motivation}</i>")
            except Exception:
                pass

    text = "\n".join(lines)
    kb   = kb_today_interactive(
        habits_with_done, today_tasks, overdue,
        mood_today, has_note
    )
    return text, kb


async def _get_smart_motivation(
    user: User,
    done_habits: int, total_habits: int,
    tasks_today: int, overdue: int,
    mood: int | None,
) -> str:
    """ИИ-фраза с учётом реальных данных пользователя."""
    import httpx

    pct  = round(done_habits / total_habits * 100) if total_habits > 0 else 0
    name = user.name or "друг"
    mood_str = f"настроение сегодня {MOOD_LABELS.get(mood, 'не указано')}" if mood else ""
    overdue_str = f", {overdue} просроченных задач" if overdue else ""
    disc = user.discipline_score or 50

    from app.services.ai_service import STYLE_DESCRIPTION
    style = STYLE_DESCRIPTION.get(user.style, "нейтральный")

    prompt = (
        f"Дай ОДНУ конкретную мотивирующую фразу для плана дня.\n"
        f"Данные: {name}, выполнено {done_habits}/{total_habits} привычек ({pct}%), "
        f"{tasks_today} задач на сегодня{overdue_str}, discipline={disc}/100"
        + (f", {mood_str}" if mood_str else "") + f".\n"
        f"Стиль: {style}.\n"
        f"Важно: фраза конкретная, на основе цифр выше, не абстрактная. Без вступлений. "
        f"Максимум 1-2 предложения."
    )

    async with httpx.AsyncClient(timeout=8) as client:
        r = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 80, "temperature": 0.75
            }
        )
        return r.json()["choices"][0]["message"]["content"].strip()



# ─── Умный план ───────────────────────────────────────────────────────────────

@router.callback_query(F.data == "today:smart_plan")
async def today_smart_plan(callback: CallbackQuery) -> None:
    from app.config import settings
    from app.services.smart_plan import build_smart_plan

    if not settings.GROQ_API_KEY:
        await callback.answer("ИИ не настроен", show_alert=True); return

    await callback.message.edit_text("🧠 Составляю умный план... (~10 сек)")

    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user   = user_r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        plan_text = await build_smart_plan(session, user, settings.GROQ_API_KEY)

    b = InlineKeyboardBuilder()
    b.button(text="🔄 Обновить план",  callback_data="today:smart_plan")
    b.button(text="◀️ К плану дня",   callback_data="menu:today")
    b.adjust(2)

    await callback.message.edit_text(plan_text, reply_markup=b.as_markup(), parse_mode="HTML")
    await callback.answer()

# ─── Повторяющиеся задачи — создание следующей ───────────────────────────────

async def _spawn_next_recurring(session, task, user) -> None:
    """После выполнения повторяющейся задачи создаём следующую копию."""
    from datetime import timedelta
    from app.database.models import Task as TaskModel

    today = date_type.today()

    if task.recurring == "daily":
        next_date = today + timedelta(days=1)
    elif task.recurring == "weekly":
        next_date = today + timedelta(weeks=1)
    elif task.recurring == "monthly":
        # Следующий месяц, тот же день
        import calendar
        m = today.month % 12 + 1
        y = today.year + (1 if today.month == 12 else 0)
        d = min(today.day, calendar.monthrange(y, m)[1])
        next_date = today.replace(year=y, month=m, day=d)
    else:
        return

    new_task = TaskModel(
        user_id      = user.id,
        goal_id      = task.goal_id,
        action       = task.action,
        due_date     = next_date,
        remind_at    = task.remind_at,
        priority     = task.priority,
        tags         = task.tags,
        recurring    = task.recurring,
        repeat_days  = task.repeat_days,
        parent_task_id = task.parent_task_id or task.id,
    )
    session.add(new_task)
    await session.commit()