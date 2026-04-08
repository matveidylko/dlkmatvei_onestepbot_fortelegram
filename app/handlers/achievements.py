"""
achievements.py handler — Достижения 2.0

Экран:
1. Разблокированные по категориям
2. Прогресс-бары до следующего в каждой цепочке
3. Кнопки: «Все» / «В процессе» / «Заблокированы»
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.services.achievements import (
    ACHIEVEMENTS, format_achievement, get_user_achievements_list, get_progress_lines
)

router = Router()


def _kb(mode: str = "unlocked"):
    b = InlineKeyboardBuilder()
    b.button(text="🏅 Разблокированы" if mode != "unlocked" else "🏅 Разблокированы ✓",
             callback_data="ach:unlocked")
    b.button(text="📊 Прогресс" if mode != "progress" else "📊 Прогресс ✓",
             callback_data="ach:progress")
    b.button(text="🔒 Заблокированы" if mode != "locked" else "🔒 Заблокированы ✓",
             callback_data="ach:locked")
    b.button(text="◀️ Меню", callback_data="back:main")
    b.adjust(3, 1)
    return b.as_markup()


@router.message(Command("achievements"))
async def cmd_achievements(message: Message) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await message.answer("Сначала /start"); return
        unlocked = await get_user_achievements_list(session, user.id)
    await message.answer(
        _build_unlocked(unlocked), reply_markup=_kb("unlocked"), parse_mode="HTML"
    )


@router.callback_query(F.data == "menu:achievements")
async def menu_achievements(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        unlocked = await get_user_achievements_list(session, user.id)
    await callback.message.edit_text(
        _build_unlocked(unlocked), reply_markup=_kb("unlocked"), parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "ach:unlocked")
async def ach_unlocked(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        unlocked = await get_user_achievements_list(session, user.id)
    await callback.message.edit_text(
        _build_unlocked(unlocked), reply_markup=_kb("unlocked"), parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "ach:progress")
async def ach_progress(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        progress = await get_progress_lines(session, user)
        unlocked = await get_user_achievements_list(session, user.id)

    total = len(ACHIEVEMENTS)
    done  = len(unlocked)
    pct   = round(done / total * 100)
    overall_bar = "█" * round(pct / 10) + "░" * (10 - round(pct / 10))

    lines = [
        f"📊 <b>Прогресс до следующих достижений</b>\n",
        f"Всего: {done}/{total}  <code>{overall_bar}</code> {pct}%\n",
    ]
    if progress:
        for p in progress:
            lines.append(p)
    else:
        lines.append("🌟 Все ближайшие достижения разблокированы!")

    await callback.message.edit_text(
        "\n".join(lines), reply_markup=_kb("progress"), parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "ach:locked")
async def ach_locked(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        unlocked_set = set(await get_user_achievements_list(session, user.id))

    locked = [c for c in ACHIEVEMENTS if c not in unlocked_set]
    lines  = [f"🔒 <b>Заблокированы</b> ({len(locked)})\n"]

    # Группируем по категориям
    cats = {
        "🔥 Стрики":     [c for c in locked if "streak" in c],
        "✅ Задачи":     [c for c in locked if "tasks" in c],
        "🎯 Цели":       [c for c in locked if "goal" in c],
        "💎 Дисциплина": [c for c in locked if "discipline" in c],
        "⏱ Фокус":      [c for c in locked if "focus" in c],
        "😌 Настроение": [c for c in locked if "mood" in c],
        "📝 Дневник":    [c for c in locked if "diary" in c],
        "🤝 Buddy":      [c for c in locked if "buddy" in c],
        "✨ Особые":     [c for c in locked if c in (
            "early_bird","night_owl","weekend_warrior","all_rounder","perfectionist","marathon"
        )],
    }
    for cat, codes in cats.items():
        if codes:
            lines.append(f"\n{cat}:")
            for code in codes:
                a = ACHIEVEMENTS[code]
                lines.append(f"  ░ {a['emoji']} <i>{a['title']}</i> — {a['desc']}")

    await callback.message.edit_text(
        "\n".join(lines), reply_markup=_kb("locked"), parse_mode="HTML"
    )
    await callback.answer()


def _build_unlocked(unlocked: list[str]) -> str:
    total = len(ACHIEVEMENTS)
    done  = len(unlocked)
    pct   = round(done / total * 100) if total else 0
    bar   = "█" * round(pct / 10) + "░" * (10 - round(pct / 10))

    lines = [f"🏅 <b>Достижения</b>  {done}/{total}  <code>{bar}</code> {pct}%\n"]

    if not unlocked:
        lines.append("Пока нет достижений — начни трекинг и они появятся! 🌱")
        return "\n".join(lines)

    cats = {
        "🔥 Стрики":        [c for c in unlocked if "streak"     in c],
        "✅ Задачи":        [c for c in unlocked if "tasks"      in c],
        "🎯 Цели":          [c for c in unlocked if "goal"       in c],
        "🌿 Привычки":      [c for c in unlocked if "habits"     in c],
        "💎 Дисциплина":    [c for c in unlocked if "discipline" in c],
        "⏱ Фокус":         [c for c in unlocked if "focus"      in c],
        "😌 Настроение":    [c for c in unlocked if "mood"       in c],
        "📝 Дневник":       [c for c in unlocked if "diary"      in c],
        "🤝 Buddy":         [c for c in unlocked if "buddy"      in c],
        "❄️ Заморозки":     [c for c in unlocked if "freeze"     in c],
        "✨ Особые":        [c for c in unlocked if c in (
            "early_bird","night_owl","weekend_warrior","all_rounder","perfectionist","marathon"
        )],
    }
    for cat_name, codes in cats.items():
        if codes:
            lines.append(f"\n{cat_name}:")
            for code in codes:
                lines.append(f"  {format_achievement(code)}")

    return "\n".join(lines)