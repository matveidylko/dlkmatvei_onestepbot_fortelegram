from datetime import datetime

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.database.session import async_session_factory
from app.keyboards.goals_kb import (
    kb_goal_actions, kb_goal_type, kb_goal_tags, kb_goals_list, kb_skip_deadline
)
from app.keyboards.main_menu import kb_main_menu
from app.services.goal_service import (
    achieve_goal, create_goal, delete_goal, get_user_goals
)
from app.states.states import GoalStates, FeedbackStates
from sqlalchemy import select
from app.database.models import Goal, User

router = Router()


# ─── Список целей ─────────────────────────────────────────────────────────────

@router.callback_query(F.data == "menu:goals")
async def show_goals(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user_result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = user_result.scalar_one_or_none()
        if not user:
            await callback.answer("Сначала запусти бота: /start")
            return
        goals = await get_user_goals(session, user.id)

    if goals:
        text = f"🎯 <b>Твои цели</b> ({len(goals)}):"
    else:
        text = "🎯 <b>Целей пока нет</b>\nДобавь первую!"

    await callback.message.edit_text(text, reply_markup=kb_goals_list(goals), parse_mode="HTML")
    await callback.answer()


# ─── Просмотр цели ────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("view_goal:"))
async def view_goal(callback: CallbackQuery) -> None:
    goal_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        result = await session.execute(select(Goal).where(Goal.id == goal_id))
        goal = result.scalar_one_or_none()

    if not goal:
        await callback.answer("Цель не найдена")
        return

    from app.database.models import Task
    from datetime import date as _date

    # Тип и статус
    type_val   = goal.type.value if hasattr(goal.type, "value") else goal.type
    type_label = "🌍 Глобальная" if type_val == "global" else "📍 Локальная"
    status_icon = "✅" if goal.is_achieved else "🔄"

    # Дедлайн со срочностью
    today = _date.today()
    if goal.is_achieved:
        deadline_line = "✅ Цель достигнута!"
    elif goal.deadline:
        delta = (goal.deadline - today).days
        if delta < 0:
            deadline_line = f"🚨 Просрочено ({goal.deadline.strftime('%d.%m.%Y')})"
        elif delta == 0:
            deadline_line = "⚡️ Дедлайн сегодня!"
        elif delta <= 3:
            deadline_line = f"⚠️ Осталось {delta} дня ({goal.deadline.strftime('%d.%m')})"
        elif delta <= 7:
            deadline_line = f"📅 Через {delta} дней ({goal.deadline.strftime('%d.%m')})"
        else:
            deadline_line = f"📅 Дедлайн: {goal.deadline.strftime('%d.%m.%Y')}"
    else:
        deadline_line = "📅 Без дедлайна"

    # Прогресс задач
    async with async_session_factory() as _s:
        tasks_r = await _s.execute(
            select(Task).where(Task.goal_id == goal.id)
        )
        all_tasks  = list(tasks_r.scalars().all())
    done_tasks  = sum(1 for t in all_tasks if t.is_done)
    total_tasks = len(all_tasks)
    if total_tasks > 0:
        tpct = round(done_tasks / total_tasks * 100)
        tbar = "█" * round(tpct / 10) + "░" * (10 - round(tpct / 10))
        tasks_line = f"\n\n📋 Задачи: {done_tasks}/{total_tasks}\n<code>{tbar}</code> {tpct}%"
    else:
        tasks_line = ""

    # Ручной прогресс цели
    goal_pct  = goal.progress or 0
    goal_bar  = "█" * round(goal_pct / 10) + "░" * (10 - round(goal_pct / 10))
    progress_line = f"\n\n📊 Прогресс: <b>{goal_pct}%</b>\n<code>{goal_bar}</code>" if goal_pct > 0 else ""

    # Описание и теги
    desc = f"\n\n📝 {goal.description}" if goal.description else ""
    tags_str = ""
    if goal.tags:
        tags_list = [t.strip() for t in goal.tags.split(",") if t.strip()]
        tags_str = "\n🏷 " + "  ".join(tags_list)

    text = (
        f"{status_icon} <b>{goal.title}</b>\n"
        f"{type_label}\n\n"
        f"{deadline_line}"
        f"{progress_line}"
        f"{tasks_line}"
        f"{desc}"
        f"{tags_str}"
    )
    await callback.message.edit_text(text, reply_markup=kb_goal_actions(goal_id, is_achieved=goal.is_achieved, progress=goal.progress or 0), parse_mode="HTML")
    await callback.answer()


# ─── Добавление цели — тип ────────────────────────────────────────────────────

@router.callback_query(F.data == "add_goal")
async def add_goal_start(callback: CallbackQuery, state: FSMContext) -> None:
    from app.middlewares.premium import can_add_goal, kb_upgrade
    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = user_r.scalar_one_or_none()
        if user:
            ok, msg = await can_add_goal(session, user)
            if not ok:
                await callback.message.edit_text(msg, reply_markup=kb_upgrade(), parse_mode="HTML")
                await callback.answer()
                return
    await callback.message.edit_text(
        "🎯 Выбери <b>тип цели</b>:",
        reply_markup=kb_goal_type(),
        parse_mode="HTML"
    )
    await state.set_state(GoalStates.choosing_type)
    await callback.answer()


@router.callback_query(GoalStates.choosing_type, F.data.startswith("goal_type:"))
async def add_goal_type(callback: CallbackQuery, state: FSMContext) -> None:
    goal_type = callback.data.split(":")[1]
    await state.update_data(goal_type=goal_type)
    await callback.message.edit_text("✏️ Напиши <b>название цели</b>:", parse_mode="HTML")
    await state.set_state(GoalStates.entering_title)
    await callback.answer()


@router.message(GoalStates.entering_title)
async def add_goal_title(message: Message, state: FSMContext) -> None:
    await state.update_data(title=message.text)
    await message.answer(
        "📝 Добавь <b>описание</b> (или напиши «-» чтобы пропустить):",
        parse_mode="HTML"
    )
    await state.set_state(GoalStates.entering_description)


@router.message(GoalStates.entering_description)
async def add_goal_description(message: Message, state: FSMContext) -> None:
    description = None if message.text.strip() == "-" else message.text
    await state.update_data(description=description)
    await message.answer(
        "📅 Укажи <b>дедлайн</b>:\n"
        "<i>01.03.26 / 1.3.2026 / завтра / через неделю</i>",
        reply_markup=kb_skip_deadline(),
        parse_mode="HTML"
    )
    await state.set_state(GoalStates.entering_deadline)


@router.message(GoalStates.entering_deadline)
async def add_goal_deadline_text(message: Message, state: FSMContext) -> None:
    from app.utils.parsers import parse_date_or_error
    deadline, error = parse_date_or_error(message.text.strip())
    if error:
        await message.answer(error, parse_mode="HTML")
        return
    await state.update_data(deadline=deadline)
    await _ask_tags(message, state)


@router.callback_query(GoalStates.entering_deadline, F.data == "skip_deadline")
async def add_goal_deadline_skip(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(deadline=None)
    await _ask_tags(callback.message, state)
    await callback.answer()


async def _ask_tags(message: Message, state: FSMContext) -> None:
    await state.update_data(selected_tags=[])
    await message.answer(
        "🏷 Добавь <b>теги</b> к цели (помогут с сортировкой):",
        reply_markup=kb_goal_tags([]),
        parse_mode="HTML"
    )
    await state.set_state(GoalStates.entering_tags)


# ─── Шаг тегов при создании цели ─────────────────────────────────────────────

@router.callback_query(GoalStates.entering_tags, F.data.startswith("gtag_toggle:"))
async def goal_tag_toggle(callback: CallbackQuery, state: FSMContext) -> None:
    tag = callback.data.split(":", 1)[1]
    data = await state.get_data()
    selected = data.get("selected_tags", [])
    if tag in selected:
        selected.remove(tag)
    else:
        selected.append(tag)
    await state.update_data(selected_tags=selected)
    await callback.message.edit_reply_markup(reply_markup=kb_goal_tags(selected))
    await callback.answer()


@router.callback_query(GoalStates.entering_tags, F.data == "gtag_custom")
async def goal_tag_custom(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text("✏️ Напиши свой тег:")
    await state.set_state(GoalStates.entering_tags)
    await callback.answer()


@router.message(GoalStates.entering_tags)
async def goal_tag_custom_text(message: Message, state: FSMContext) -> None:
    tag = message.text.strip()[:30]
    data = await state.get_data()
    selected = data.get("selected_tags", [])
    if tag not in selected:
        selected.append(tag)
    await state.update_data(selected_tags=selected)
    await message.answer(
        f"✅ Тег «{tag}» добавлен!\n🏷 Текущие теги: {', '.join(selected) if selected else 'нет'}",
        reply_markup=kb_goal_tags(selected), parse_mode="HTML"
    )
    await state.set_state(GoalStates.entering_tags)


@router.callback_query(GoalStates.entering_tags, F.data.in_({"gtag_done", "gtag_skip"}))
async def goal_tag_finish(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    selected = data.get("selected_tags", []) if callback.data == "gtag_done" else []
    await _save_goal(callback.message, state, data.get("deadline"), tags=selected)
    await callback.answer()


async def _save_goal(message: Message, state: FSMContext, deadline, tags: list = None) -> None:
    data = await state.get_data()
    async with async_session_factory() as session:
        user_result = await session.execute(
            select(User).where(User.telegram_id == message.chat.id)
        )
        user = user_result.scalar_one_or_none()
        goal = await create_goal(
            session,
            user_id=user.id,
            title=data["title"],
            description=data.get("description"),
            goal_type=data["goal_type"],
            deadline=deadline,
            tags=",".join(tags) if tags else None,
        )

        # AI подсказка
        from app.config import settings
        from app.services.ai_tips import get_goal_tip
        tip = await get_goal_tip(user, goal.title, goal.type, settings.GROQ_API_KEY)

    await state.clear()
    text = f"✅ Цель <b>«{goal.title}»</b> добавлена!"
    if tip:
        text += f"\n\n💡 <i>{tip}</i>"
    await message.answer(text, reply_markup=kb_main_menu(), parse_mode="HTML")


# ─── Действия над целью ───────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("achieve_goal:"))
async def on_achieve_goal(callback: CallbackQuery) -> None:
    goal_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        user_result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = user_result.scalar_one_or_none()
        success = await achieve_goal(session, goal_id, user.id)

    if success:
        from app.services.achievements import check_and_award, format_achievement
        new_achievements = []
        async with async_session_factory() as session2:
            ur = await session2.execute(select(User).where(User.telegram_id == callback.from_user.id))
            u = ur.scalar_one_or_none()
            if u:
                new_achievements = await check_and_award(session2, u, "goal_done")
        await callback.message.edit_text("🏆 Цель выполнена! Так держать!", reply_markup=kb_main_menu())
        for code in new_achievements:
            if code == "__premium_granted__":
                await callback.message.answer(
                    "⭐️ <b>За достижение тебе выдан Premium на 7 дней!</b>\n\nВсе Premium-функции уже доступны 🎊",
                    parse_mode="HTML"
                )
                continue
            await callback.message.answer(
                f"🎉 <b>Новое достижение!</b>\n{format_achievement(code)}", parse_mode="HTML"
            )
    await callback.answer()


@router.callback_query(F.data.startswith("delete_goal:"))
async def on_delete_goal(callback: CallbackQuery) -> None:
    goal_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        user_result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = user_result.scalar_one_or_none()
        await delete_goal(session, goal_id, user.id)

    await callback.message.edit_text(
        "🗑 Цель удалена.",
        reply_markup=kb_main_menu()
    )
    await callback.answer()




# ─── Прогресс цели ────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("goal_progress:"))
async def goal_progress_menu(callback: CallbackQuery) -> None:
    """Экран обновления прогресса цели — с быстрыми кнопками."""
    goal_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        result = await session.execute(select(Goal).where(Goal.id == goal_id))
        goal = result.scalar_one_or_none()
    if not goal:
        await callback.answer("Цель не найдена"); return

    current = goal.progress or 0
    bar = "█" * round(current / 10) + "░" * (10 - round(current / 10))

    b = InlineKeyboardBuilder()
    # Быстрые кнопки: +10%, +25% и точные значения
    next10 = min(current + 10, 100)
    next25 = min(current + 25, 100)
    if next10 < 100:
        b.button(text=f"➕ +10% → {next10}%", callback_data=f"goal_set_progress:{goal_id}:{next10}")
    if next25 < 100:
        b.button(text=f"➕ +25% → {next25}%", callback_data=f"goal_set_progress:{goal_id}:{next25}")

    # Точные значения
    for pct in [25, 50, 75, 100]:
        mark = " ✓" if goal.progress == pct else ""
        b.button(text=f"{pct}%{mark}", callback_data=f"goal_set_progress:{goal_id}:{pct}")

    b.button(text="◀️ Назад", callback_data=f"view_goal:{goal_id}")
    b.adjust(2, 4, 1)

    # Милстоуны
    milestones = _get_milestones(current)
    ms_text = ""
    if milestones:
        ms_text = "\n\n" + "\n".join(f"  {'✅' if m['done'] else '⬜'} {m['pct']}% — <i>{m['label']}</i>" for m in milestones)

    await callback.message.edit_text(
        f"📊 <b>{goal.title}</b>\n\n"
        f"Текущий прогресс: <b>{current}%</b>\n"
        f"<code>{bar}</code>"
        f"{ms_text}\n\n"
        "Обнови прогресс:",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


def _get_milestones(current_pct: int) -> list[dict]:
    """Автоматические вехи прогресса цели."""
    return [
        {"pct": 25,  "label": "Старт взят",       "done": current_pct >= 25},
        {"pct": 50,  "label": "Половина пути",     "done": current_pct >= 50},
        {"pct": 75,  "label": "Финальный рывок",   "done": current_pct >= 75},
        {"pct": 100, "label": "Цель достигнута! 🏆","done": current_pct >= 100},
    ]


@router.callback_query(F.data.startswith("goal_set_progress:"))
async def goal_set_progress(callback: CallbackQuery) -> None:
    _, goal_id_s, pct_s = callback.data.split(":")
    goal_id, pct = int(goal_id_s), int(pct_s)

    async with async_session_factory() as session:
        result = await session.execute(select(Goal).where(Goal.id == goal_id))
        goal = result.scalar_one_or_none()
        if not goal:
            await callback.answer(); return
        goal.progress = pct
        # Автозакрытие при 100%
        if pct == 100 and not goal.is_achieved:
            goal.is_achieved = True
            user_r = await session.execute(
                select(User).where(User.id == goal.user_id)
            )
            user = user_r.scalar_one_or_none()
            await session.commit()
            if user:
                from app.services.achievements import check_and_award, format_achievement
                new_ach = await check_and_award(session, user, "goal_done")
                await callback.message.edit_text(
                    f"🏆 <b>Цель достигнута!</b>\n\n<b>{goal.title}</b> — 100%",
                    reply_markup=kb_main_menu(), parse_mode="HTML"
                )
                for code in new_ach:
                    if code != "__premium_granted__":
                        await callback.message.answer(
                            f"🎉 <b>Новое достижение!</b>\n{format_achievement(code)}", parse_mode="HTML"
                        )
                await callback.answer("🏆 Цель закрыта!"); return
        else:
            await session.commit()

    bar = "█" * round(pct / 10) + "░" * (10 - round(pct / 10))
    await callback.answer(f"✅ Прогресс: {pct}%")
    # Обновляем карточку цели
    await callback.message.edit_text(
        f"✅ Прогресс обновлён!\n\n"
        f"<b>{goal.title}</b>\n"
        f"<code>{bar}</code> <b>{pct}%</b>",
        reply_markup=_kb_back_goal(goal_id),
        parse_mode="HTML"
    )


def _kb_back_goal(goal_id: int):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    b = InlineKeyboardBuilder()
    b.button(text="◀️ К цели", callback_data=f"view_goal:{goal_id}")
    b.button(text="🎯 Все цели", callback_data="menu:goals")
    b.adjust(2)
    return b.as_markup()

# ─── Назад ────────────────────────────────────────────────────────────────────