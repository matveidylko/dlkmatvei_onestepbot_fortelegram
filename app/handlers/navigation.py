"""
navigation.py — Центральный роутер навигации

Обрабатывает все back: callback'и.
Единая точка — легко менять навигацию без поиска по всем файлам.
"""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()


@router.callback_query(F.data == "back:main")
async def back_to_main(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
    is_premium = user.subscription_status == "premium" if user else False
    await callback.message.edit_text(
        "Главное меню",
        reply_markup=kb_main_menu(is_premium=is_premium)
    )
    await callback.answer()


@router.callback_query(F.data == "back:habits")
async def back_to_habits(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    from app.handlers.habits import show_habits
    await show_habits(callback)


@router.callback_query(F.data == "back:tasks")
async def back_to_tasks(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    from app.handlers.tasks import show_tasks
    await show_tasks(callback)


@router.callback_query(F.data == "back:goals")
async def back_to_goals(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    from app.handlers.goals import show_goals
    await show_goals(callback)


@router.callback_query(F.data == "back:events")
async def back_to_events(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    from app.handlers.events import show_events
    await show_events(callback)


@router.callback_query(F.data == "back:stats")
async def back_to_stats(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    from app.handlers.stats import menu_stats
    await menu_stats(callback)