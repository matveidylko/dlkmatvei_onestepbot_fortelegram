"""
quick_input.py — Обработчик быстрого ввода

Команда /add или кнопка ⚡️ в главном меню.
Пользователь пишет одной строкой — бот парсит и предлагает подтвердить.

Примеры:
  /add Бег 7:00 каждый пн ср пт
  /add Позвонить маме завтра 15:00 🔴
  /add Читать 30мин каждый день вечером
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.services.quick_input import describe_parsed, parse_quick_input

router = Router()


class QuickInputStates(StatesGroup):
    waiting_input  = State()
    confirming     = State()


# ─── Точка входа ─────────────────────────────────────────────────────────────

@router.message(Command("add"))
async def cmd_add(message: Message, state: FSMContext) -> None:
    # /add Текст сразу в команде
    text = message.text.strip()[len("/add"):].strip()
    if text:
        await _process_input(message, state, text)
    else:
        await message.answer(
            "⚡️ <b>Быстрый ввод</b>\n\n"
            "Напиши задачу или привычку одной строкой:\n\n"
            "<i>• Бег 7:00 каждый пн ср пт\n"
            "• Позвонить маме завтра в 15:00 🔴\n"
            "• Купить продукты сегодня\n"
            "• Читать 20мин каждый день\n"
            "• Встреча с командой в пятницу 10:00</i>",
            parse_mode="HTML"
        )
        await state.set_state(QuickInputStates.waiting_input)


@router.callback_query(F.data == "menu:quick_add")
async def menu_quick_add(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text(
        "⚡️ <b>Быстрый ввод</b>\n\n"
        "Напиши одной строкой — бот всё поймёт:\n\n"
        "<i>• Бег 7:00 каждый пн ср пт\n"
        "• Позвонить маме завтра 15:00 🔴\n"
        "• Читать 20мин каждый день\n"
        "• Встреча с командой в пятницу 10:00\n"
        "• Купить продукты сегодня 🟢</i>\n\n"
        "🔴🟡🟢 — приоритет задачи\n"
        "Слова «каждый пн ср» создают привычку\n"
        "«завтра», «в пятницу» — ставят дедлайн",
        parse_mode="HTML"
    )
    await state.set_state(QuickInputStates.waiting_input)
    await callback.answer()


@router.message(QuickInputStates.waiting_input)
async def quick_input_text(message: Message, state: FSMContext) -> None:
    await _process_input(message, state, message.text.strip())


async def _process_input(message: Message, state: FSMContext, text: str) -> None:
    parsed = parse_quick_input(text)
    desc   = describe_parsed(parsed)

    await state.update_data(parsed=parsed)

    b = InlineKeyboardBuilder()
    b.button(text="✅ Создать", callback_data="qi:confirm")
    b.button(text="✏️ Изменить", callback_data="qi:edit")
    b.button(text="❌ Отмена", callback_data="qi:cancel")
    b.adjust(2, 1)

    await message.answer(
        f"{'🔥' if parsed['type'] == 'habit' else '✅'} <b>Распознал:</b>\n\n{desc}\n\n"
        f"Всё верно?",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(QuickInputStates.confirming)


@router.callback_query(QuickInputStates.confirming, F.data == "qi:confirm")
async def quick_confirm(callback: CallbackQuery, state: FSMContext) -> None:
    data   = await state.get_data()
    parsed = data.get("parsed", {})

    async with async_session_factory() as session:
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user   = user_r.scalar_one_or_none()
        if not user:
            await callback.answer(); await state.clear(); return

        if parsed["type"] == "habit":
            await _create_habit_from_parsed(session, callback, user, parsed)
        else:
            await _create_task_from_parsed(session, callback, user, parsed)

    await state.clear()


async def _create_habit_from_parsed(session, callback, user, p: dict) -> None:
    from app.middlewares.premium import can_add_habit, kb_upgrade
    ok, msg = await can_add_habit(session, user)
    if not ok:
        await callback.message.edit_text(msg, reply_markup=kb_upgrade(), parse_mode="HTML")
        await callback.answer(); return

    from app.services.habit_service import create_habit
    from app.scheduler.jobs import register_habit_reminder

    habit = await create_habit(
        session,
        user_id=user.id,
        action=p["action"],
        remind_at=p["remind_at"],
        duration_minutes=p.get("duration_minutes"),
        repeat_days=p.get("repeat_days"),
    )
    register_habit_reminder(callback.bot, habit, user)

    await callback.message.edit_text(
        f"🔥 <b>Привычка создана!</b>\n\n"
        f"<b>{habit.action}</b>\n"
        + (f"⏰ {habit.remind_at}\n" if habit.remind_at else "")
        + (f"📅 Дни: {habit.repeat_days}\n" if habit.repeat_days else "Каждый день\n")
        + "\nНачни сегодня и не прерывай серию! 🔥",
        reply_markup=kb_main_menu(),
        parse_mode="HTML"
    )
    await callback.answer("✅ Привычка добавлена!")


async def _create_task_from_parsed(session, callback, user, p: dict) -> None:
    from app.middlewares.premium import can_add_task, kb_upgrade
    ok, msg = await can_add_task(session, user)
    if not ok:
        await callback.message.edit_text(msg, reply_markup=kb_upgrade(), parse_mode="HTML")
        await callback.answer(); return

    from app.services.task_service import create_task
    from app.scheduler.jobs import register_task_reminder

    task = await create_task(
        session,
        user_id=user.id,
        action=p["action"],
        due_date=p.get("due_date"),
        remind_at=p.get("remind_at"),
        priority=p.get("priority", 2),
        recurring=p.get("recurring"),
        repeat_days=p.get("repeat_days"),
    )
    if task.remind_at:
        register_task_reminder(callback.bot, task, user)

    pmap = {1: "🔴", 2: "🟡", 3: "🟢"}
    due_str = task.due_date.strftime("%d.%m.%Y") if task.due_date else "без срока"

    await callback.message.edit_text(
        f"✅ <b>Задача создана!</b>\n\n"
        f"{pmap.get(task.priority,'')} <b>{task.action}</b>\n"
        f"📅 {due_str}"
        + (f"\n⏰ {task.remind_at}" if task.remind_at else "")
        + (f"\n🔁 {task.recurring}" if task.recurring else ""),
        reply_markup=kb_main_menu(),
        parse_mode="HTML"
    )
    await callback.answer("✅ Задача добавлена!")


@router.callback_query(QuickInputStates.confirming, F.data == "qi:edit")
async def quick_edit(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text(
        "✏️ Напиши заново — уточни что нужно изменить:",
        parse_mode="HTML"
    )
    await state.set_state(QuickInputStates.waiting_input)
    await callback.answer()


@router.callback_query(QuickInputStates.confirming, F.data == "qi:cancel")
async def quick_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_text("❌ Отменено.", reply_markup=kb_main_menu())
    await callback.answer()