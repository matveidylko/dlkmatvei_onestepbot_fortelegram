"""
briefing.py — Утренний брифинг с кнопками Выполнить / Добавить
"""
from datetime import date as date_type

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.config import settings
from app.database.models import Event, Goal, Habit, HabitLog, Task, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.middlewares.premium import can_use_briefing, kb_upgrade
from app.services.ai_briefing import breakdown_goal_to_tasks, generate_morning_briefing
from app.services.task_service import create_task
from app.utils.safe_parse import cb_int

router = Router()

WEEKDAY_MAP = {0: "mon", 1: "tue", 2: "wed", 3: "thu", 4: "fri", 5: "sat", 6: "sun"}


class BriefingStates(StatesGroup):
    adding_item = State()


def kb_briefing_main():
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Выполнить",  callback_data="brief:done_menu")
    builder.button(text="➕ Добавить",   callback_data="brief:add_menu")
    builder.button(text="◀️ Меню",       callback_data="back:main")
    builder.adjust(2, 1)
    return builder.as_markup()


def kb_done_menu(habits: list, tasks: list, events: list):
    builder = InlineKeyboardBuilder()
    for h in habits[:5]:
        builder.button(text=f"🔥 {h.action[:30]}", callback_data=f"brief:done_habit:{h.id}")
    for t in tasks[:5]:
        builder.button(text=f"✅ {t.action[:30]}", callback_data=f"brief:done_task:{t.id}")
    for e in events[:3]:
        builder.button(text=f"📅 {e.action[:30]}", callback_data=f"brief:done_event:{e.id}")
    builder.button(text="◀️ Назад", callback_data="brief:back")
    builder.adjust(1)
    return builder.as_markup()


def kb_add_menu(suggestions: list[dict]):
    builder = InlineKeyboardBuilder()
    for i, s in enumerate(suggestions):
        icon = "🔥" if s["type"] == "habit" else "✅" if s["type"] == "task" else "📅"
        builder.button(text=f"{icon} {s['title'][:35]}", callback_data=f"brief:add_item:{i}")
    builder.button(text="◀️ Назад", callback_data="brief:back")
    builder.adjust(1)
    return builder.as_markup()


# ─── /briefing ────────────────────────────────────────────────────────────────

@router.message(Command("briefing"))
async def cmd_briefing(message: Message) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, message.from_user.id)
        if not user:
            await message.answer("Сначала /start"); return
        ok, msg = await can_use_briefing(user)
        if not ok:
            await message.answer(msg, reply_markup=kb_upgrade(), parse_mode="HTML"); return
        if not settings.GROQ_API_KEY:
            await message.answer("❌ ИИ не настроен — добавь GROQ_API_KEY в .env"); return
        await message.answer("☀️ Готовлю брифинг...")
        text = await generate_morning_briefing(session, user, settings.GROQ_API_KEY)

    await message.answer(
        f"☀️ <b>Доброе утро, {user.name or ''}!</b>\n\n{text}",
        reply_markup=kb_briefing_main(), parse_mode="HTML"
    )


@router.callback_query(F.data == "menu:briefing")
async def menu_briefing(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        if not user:
            await callback.message.edit_text("Сначала /start"); return
        ok, msg = await can_use_briefing(user)
        if not ok:
            await callback.message.edit_text(msg, reply_markup=kb_upgrade(), parse_mode="HTML")
            await callback.answer(); return
        if not settings.GROQ_API_KEY:
            await callback.message.edit_text("❌ ИИ не настроен — добавь GROQ_API_KEY в .env"); return
        await callback.message.edit_text("☀️ Готовлю брифинг…")
        try:
            text = await generate_morning_briefing(session, user, settings.GROQ_API_KEY)
        except Exception:
            await callback.message.edit_text(
                "⚠️ ИИ временно недоступен. Попробуй через минуту.",
                reply_markup=kb_briefing_main()
            )
            await callback.answer(); return

    try:
        await callback.message.edit_text(
            f"☀️ <b>Доброе утро, {user.name or ''}!</b>\n\n{text}",
            reply_markup=kb_briefing_main(), parse_mode="HTML"
        )
    except Exception:
        await callback.message.answer(
            f"☀️ <b>Доброе утро, {user.name or ''}!</b>\n\n{text}",
            reply_markup=kb_briefing_main(), parse_mode="HTML"
        )
    await callback.answer()


@router.callback_query(F.data == "brief:back")
async def brief_back(callback: CallbackQuery) -> None:
    await callback.message.edit_text(
        "☀️ <b>Брифинг</b>\n\nЧто хочешь сделать?",
        reply_markup=kb_briefing_main(), parse_mode="HTML"
    )
    await callback.answer()


# ─── Выполнить ────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "brief:done_menu")
async def brief_done_menu(callback: CallbackQuery) -> None:
    today    = date_type.today()
    today_wd = WEEKDAY_MAP[today.weekday()]

    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)

        habits_r = await session.execute(
            select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        )
        all_habits = list(habits_r.scalars().all())
        # Только сегодняшние + не выполненные
        done_ids_r = await session.execute(
            select(HabitLog.habit_id).where(
                HabitLog.habit_id.in_([h.id for h in all_habits]),
                HabitLog.date == today, HabitLog.completed == True
            )
        )
        done_ids = set(done_ids_r.scalars().all())
        habits = [h for h in all_habits
                  if h.id not in done_ids and
                  (not h.repeat_days or today_wd in h.repeat_days.split(","))]

        tasks_r = await session.execute(
            select(Task).where(
                Task.user_id == user.id, Task.is_done == False, Task.due_date == today
            )
        )
        tasks = list(tasks_r.scalars().all())

        events_r = await session.execute(
            select(Event).where(Event.user_id == user.id, Event.is_active == True,
                                Event.event_date == today)
        )
        events = list(events_r.scalars().all())

    if not habits and not tasks and not events:
        await callback.message.edit_text(
            "🎉 Всё выполнено на сегодня!", reply_markup=kb_briefing_main()
        )
        await callback.answer(); return

    await callback.message.edit_text(
        "✅ <b>Что выполнено?</b>\nВыбери:",
        reply_markup=kb_done_menu(habits, tasks, events),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("brief:done_habit:"))
async def brief_done_habit(callback: CallbackQuery) -> None:
    habit_id = cb_int(callback.data, 2)
    from app.services.habit_service import mark_habit_done
    from app.services.stats_service import record_habit_done
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        habit = await mark_habit_done(session, habit_id, user.id)
        await record_habit_done(session, user.id)
    await callback.answer(f"✅ {habit.action if habit else 'Готово'}!")
    await brief_done_menu(callback)


@router.callback_query(F.data.startswith("brief:done_task:"))
async def brief_done_task(callback: CallbackQuery) -> None:
    task_id = cb_int(callback.data, 2)
    from app.services.task_service import mark_task_done
    from app.services.stats_service import record_task_done
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        task = await mark_task_done(session, task_id, user.id)
        if task:
            await record_task_done(session, user.id)
    await callback.answer(f"✅ {task.action if task else 'Готово'}!")
    await brief_done_menu(callback)


@router.callback_query(F.data.startswith("brief:done_event:"))
async def brief_done_event(callback: CallbackQuery) -> None:
    await callback.answer("📅 Событие отмечено!")
    await brief_done_menu(callback)


# ─── Добавить ─────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "brief:add_menu")
async def brief_add_menu(callback: CallbackQuery) -> None:
    if not settings.GROQ_API_KEY:
        await callback.answer("GROQ_API_KEY не настроен", show_alert=True); return

    await callback.message.edit_text("🤖 Анализирую и подбираю...")
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        suggestions = await _get_ai_suggestions(session, user)

    if not suggestions:
        await callback.message.edit_text(
            "🤖 Предложений нет — всё уже спланировано!",
            reply_markup=kb_briefing_main()
        )
        await callback.answer(); return

    # Сохраняем suggestions в callback data через message edit
    import json
    text = "🤖 <b>ИИ предлагает добавить:</b>"
    await callback.message.edit_text(
        text, reply_markup=kb_add_menu(suggestions), parse_mode="HTML"
    )
    # Кэшируем в FSM недоступно из callback без state — используем глобальный кэш
    _suggestions_cache[callback.from_user.id] = suggestions
    await callback.answer()


_suggestions_cache: dict[int, list] = {}


@router.callback_query(F.data.startswith("brief:add_item:"))
async def brief_add_item(callback: CallbackQuery) -> None:
    idx = cb_int(callback.data, 2)
    suggestions = _suggestions_cache.get(callback.from_user.id, [])
    if idx >= len(suggestions):
        await callback.answer("Ошибка"); return

    item = suggestions[idx]
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        if item["type"] == "task":
            await create_task(session, user_id=user.id, action=item["title"])
            await callback.answer(f"✅ Задача добавлена!")
        elif item["type"] == "habit":
            from app.services.habit_service import create_habit
            await create_habit(session, user_id=user.id, action=item["title"])
            await callback.answer(f"🔥 Привычка добавлена!")
        else:
            await callback.answer(f"📅 Добавь событие через /menu")
            return

    # Убираем добавленный элемент
    suggestions.pop(idx)
    _suggestions_cache[callback.from_user.id] = suggestions
    if suggestions:
        await callback.message.edit_reply_markup(reply_markup=kb_add_menu(suggestions))
    else:
        await callback.message.edit_text("✅ Всё добавлено!", reply_markup=kb_briefing_main())


async def _get_ai_suggestions(session, user: User) -> list[dict]:
    """ИИ анализирует текущее состояние и предлагает что добавить."""
    import httpx
    today = date_type.today()

    goals_r = await session.execute(
        select(Goal).where(Goal.user_id == user.id, Goal.is_active == True).limit(3)
    )
    goals = list(goals_r.scalars().all())

    habits_count_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    habits = list(habits_count_r.scalars().all())

    tasks_r = await session.execute(
        select(Task).where(Task.user_id == user.id, Task.is_done == False).limit(5)
    )
    tasks = list(tasks_r.scalars().all())

    from app.services.ai_service import STYLE_DESCRIPTION
    style_desc = STYLE_DESCRIPTION.get(user.style, "")
    name = user.name or "пользователь"

    goals_str  = ", ".join(g.title for g in goals) or "нет"
    habits_str = ", ".join(h.action for h in habits[:5]) or "нет"
    tasks_str  = ", ".join(t.action for t in tasks[:5]) or "нет"

    prompt = (
        f"Пользователь {name}, стиль: {style_desc}.\n"
        f"Цели: {goals_str}\nПривычки: {habits_str}\nАктивные задачи: {tasks_str}\n\n"
        f"Предложи 3-4 конкретных действия на сегодня (задачи или привычки) "
        f"исходя из его целей и текущей нагрузки.\n"
        f"Ответь ТОЛЬКО JSON массивом: "
        f'[{{"type":"task","title":"..."}},{{"type":"habit","title":"..."}}]\n'
        f"Без вступлений, только JSON. На русском."
    )
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                json={"model": "llama-3.3-70b-versatile",
                      "messages": [{"role": "user", "content": prompt}],
                      "max_tokens": 300, "temperature": 0.7}
            )
            raw = r.json()["choices"][0]["message"]["content"].strip()
            import json, re
            match = re.search(r'\[.*\]', raw, re.DOTALL)
            if match:
                return json.loads(match.group(0))
    except Exception:
        pass
    return []


# ─── ИИ-разбивка цели ─────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("ai_breakdown:"))
async def ai_breakdown(callback: CallbackQuery) -> None:
    goal_id = cb_int(callback.data, 1)
    if not settings.GROQ_API_KEY:
        await callback.answer("GROQ_API_KEY не настроен", show_alert=True); return

    await callback.message.edit_text("🤖 Разбиваю цель на задачи...")
    async with async_session_factory() as session:
        goal_r = await session.execute(select(Goal).where(Goal.id == goal_id))
        goal   = goal_r.scalar_one_or_none()
        if not goal:
            await callback.message.edit_text("Цель не найдена", reply_markup=kb_main_menu()); return
        user = await _get_user(session, callback.from_user.id)
        task_names = await breakdown_goal_to_tasks(user, goal.title, goal.description, settings.GROQ_API_KEY)
        created = []
        for name in task_names:
            t = await create_task(session, user_id=user.id, action=name, goal_id=goal_id)
            created.append(t)

    lines = [f"🤖 <b>«{goal.title}» разбита на задачи:</b>\n"]
    for i, t in enumerate(created, 1):
        lines.append(f"{i}. {t.action}")

    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Задачи", callback_data="menu:tasks")
    builder.button(text="◀️ Меню",  callback_data="back:main")
    builder.adjust(2)
    await callback.message.edit_text("\n".join(lines), reply_markup=builder.as_markup(), parse_mode="HTML")
    await callback.answer()


async def _get_user(session, tg_id: int) -> User | None:
    r = await session.execute(select(User).where(User.telegram_id == tg_id))
    return r.scalar_one_or_none()