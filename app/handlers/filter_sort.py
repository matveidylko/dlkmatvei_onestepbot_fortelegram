"""
filter_sort.py — Фильтрация и сортировка задач, привычек, целей
по тегам или целям. Доступно из меню задач, привычек, целей.
"""
from aiogram import F, Router
from aiogram.types import CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import Goal, Habit, Task, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()


# ─── Клавиатуры фильтрации ────────────────────────────────────────────────────

def kb_filter_menu(entity: str):
    """entity = tasks | habits | goals"""
    b = InlineKeyboardBuilder()
    b.button(text="🏷 По тегу",  callback_data=f"filter:{entity}:tag")
    b.button(text="🎯 По цели",  callback_data=f"filter:{entity}:goal")
    b.button(text="📋 Все",      callback_data=f"filter:{entity}:all")
    b.button(text="◀️ Назад",    callback_data=f"menu:{entity}")
    b.adjust(2, 2)
    return b.as_markup()


def kb_tag_filter(tags: list[str], entity: str):
    b = InlineKeyboardBuilder()
    for tag in tags:
        b.button(text=f"🏷 {tag}", callback_data=f"filter_by_tag:{entity}:{tag}")
    b.button(text="◀️ Назад", callback_data=f"filter:{entity}:back")
    b.adjust(2)
    return b.as_markup()


def kb_goal_filter(goals: list[Goal], entity: str):
    b = InlineKeyboardBuilder()
    for goal in goals:
        icon = "🌍" if (goal.type.value if hasattr(goal.type, "value") else goal.type) == "global" else "📍"
        b.button(text=f"{icon} {goal.title[:25]}", callback_data=f"filter_by_goal:{entity}:{goal.id}")
    b.button(text="◀️ Назад", callback_data=f"filter:{entity}:back")
    b.adjust(1)
    return b.as_markup()


def _parse_tags(tags_str: str | None) -> list[str]:
    if not tags_str:
        return []
    return [t.strip() for t in tags_str.split(",") if t.strip()]


# ─── Открыть меню фильтра ─────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("open_filter:"))
async def open_filter(callback: CallbackQuery) -> None:
    entity = callback.data.split(":")[1]
    await callback.message.edit_text(
        f"🔍 <b>Фильтр</b> — выбери способ сортировки:",
        reply_markup=kb_filter_menu(entity),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("filter:"))
async def filter_choose(callback: CallbackQuery) -> None:
    parts  = callback.data.split(":")
    entity = parts[1]
    mode   = parts[2]

    if mode == "back":
        await callback.message.edit_text("Главное меню:", reply_markup=kb_main_menu())
        await callback.answer(); return

    if mode == "all":
        # Перенаправляем в обычный список
        await callback.message.edit_text(
            "Главное меню:", reply_markup=kb_main_menu()
        )
        # Эмулируем переход в нужный раздел
        await callback.answer()
        return

    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return

        if mode == "tag":
            # Собираем все теги из нужной сущности
            if entity == "tasks":
                items_r = await session.execute(
                    select(Task).where(Task.user_id == user.id, Task.is_done == False)
                )
            elif entity == "habits":
                items_r = await session.execute(
                    select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
                )
            else:
                items_r = await session.execute(
                    select(Goal).where(Goal.user_id == user.id, Goal.is_active == True)
                )
            items = list(items_r.scalars().all())
            all_tags = []
            for item in items:
                all_tags.extend(_parse_tags(item.tags))
            unique_tags = sorted(set(all_tags))
            if not unique_tags:
                await callback.answer("Нет тегов — добавь теги к задачам/целям/привычкам", show_alert=True)
                return
            await callback.message.edit_text(
                "🏷 Выбери тег:",
                reply_markup=kb_tag_filter(unique_tags, entity),
                parse_mode="HTML"
            )

        elif mode == "goal":
            goals_r = await session.execute(
                select(Goal).where(Goal.user_id == user.id, Goal.is_active == True)
            )
            goals = list(goals_r.scalars().all())
            if not goals:
                await callback.answer("Нет активных целей", show_alert=True); return
            await callback.message.edit_text(
                "🎯 Выбери цель:",
                reply_markup=kb_goal_filter(goals, entity),
                parse_mode="HTML"
            )
    await callback.answer()


# ─── Фильтр по тегу ──────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("filter_by_tag:"))
async def filter_by_tag(callback: CallbackQuery) -> None:
    parts  = callback.data.split(":", 2)
    entity = parts[1]
    tag    = parts[2]

    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user: await callback.answer(); return

        lines = [f"🏷 <b>Тег: {tag}</b>\n"]

        if entity in ("tasks", "all"):
            tasks_r = await session.execute(
                select(Task).where(Task.user_id == user.id, Task.is_done == False)
            )
            tasks = [t for t in tasks_r.scalars().all() if tag in _parse_tags(t.tags)]
            if tasks:
                lines.append("✅ <b>Задачи:</b>")
                pmap = {1: "🔴", 2: "🟡", 3: "🟢"}
                for t in tasks:
                    lines.append(f"  {pmap.get(t.priority,'⬜')} {t.action}")
                lines.append("")

        if entity in ("habits", "all"):
            habits_r = await session.execute(
                select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
            )
            habits = [h for h in habits_r.scalars().all() if tag in _parse_tags(h.tags)]
            if habits:
                lines.append("🔥 <b>Привычки:</b>")
                for h in habits:
                    lines.append(f"  • {h.action} 🔥{h.streak_current}")
                lines.append("")

        if entity in ("goals", "all"):
            goals_r = await session.execute(
                select(Goal).where(Goal.user_id == user.id, Goal.is_active == True)
            )
            goals = [g for g in goals_r.scalars().all() if tag in _parse_tags(g.tags)]
            if goals:
                lines.append("🎯 <b>Цели:</b>")
                for g in goals:
                    lines.append(f"  • {g.title}")

    if len(lines) == 1:
        lines.append("<i>Ничего не найдено с этим тегом</i>")

    b = InlineKeyboardBuilder()
    b.button(text="🔍 Другой тег",  callback_data=f"filter:{entity}:tag")
    b.button(text="◀️ Меню",        callback_data="back:main")
    b.adjust(2)

    await callback.message.edit_text(
        "\n".join(lines), reply_markup=b.as_markup(), parse_mode="HTML"
    )
    await callback.answer()


# ─── Фильтр по цели ──────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("filter_by_goal:"))
async def filter_by_goal(callback: CallbackQuery) -> None:
    parts   = callback.data.split(":")
    entity  = parts[1]
    goal_id = int(parts[2])

    async with async_session_factory() as session:
        goal_r = await session.execute(select(Goal).where(Goal.id == goal_id))
        goal   = goal_r.scalar_one_or_none()

        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user or not goal: await callback.answer(); return

        tasks_r = await session.execute(
            select(Task).where(Task.user_id == user.id, Task.goal_id == goal_id, Task.is_done == False)
        )
        tasks = list(tasks_r.scalars().all())

    lines = [f"🎯 <b>Цель: {goal.title}</b>\n"]
    if tasks:
        lines.append(f"✅ <b>Задачи ({len(tasks)}):</b>")
        pmap = {1: "🔴", 2: "🟡", 3: "🟢"}
        for t in tasks:
            lines.append(f"  {pmap.get(t.priority,'⬜')} {t.action}")
    else:
        lines.append("<i>Задач по этой цели нет</i>")

    b = InlineKeyboardBuilder()
    b.button(text="🎯 Другая цель", callback_data=f"filter:{entity}:goal")
    b.button(text="◀️ Меню",        callback_data="back:main")
    b.adjust(2)

    await callback.message.edit_text(
        "\n".join(lines), reply_markup=b.as_markup(), parse_mode="HTML"
    )
    await callback.answer()