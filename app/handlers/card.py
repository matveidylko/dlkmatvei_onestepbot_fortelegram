"""
card.py — Визитка пользователя /card

Генерирует красивое HTML-сообщение с ключевой статистикой.
Можно поделиться в любом чате.
"""
from datetime import date as date_type, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select

from app.database.models import Habit, HabitLog, Task, User
from app.database.session import async_session_factory
from app.services.gamification import LEAGUE_LABELS, level_from_xp, xp_for_level

router = Router()

LEAGUE_EMOJI = {
    "bronze":  "🥉",
    "silver":  "🥈",
    "gold":    "🥇",
    "diamond": "💎",
    "legend":  "👑",
}


async def _build_card_text(user: User, session) -> str:
    today  = date_type.today()
    d30    = today - timedelta(days=29)

    # Привычки
    habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    habits = list(habits_r.scalars())

    # Лучший стрик
    best_streak  = max((h.streak_best or 0) for h in habits) if habits else 0
    cur_streak   = max((h.streak_current or 0) for h in habits) if habits else 0

    # Выполнено за 30 дней
    done_r = await session.execute(
        select(func.count(HabitLog.id)).where(
            HabitLog.habit_id.in_([h.id for h in habits]),
            HabitLog.date      >= d30,
            HabitLog.completed == True,
        )
    )
    done_30 = done_r.scalar() or 0

    # Задачи
    tasks_r = await session.execute(
        select(func.count(Task.id)).where(
            Task.user_id == user.id,
            Task.is_done == True,
        )
    )
    tasks_total = tasks_r.scalar() or 0

    # Уровень
    level  = user.level or 1
    xp     = user.xp or 0
    league = user.league or "bronze"
    league_label = LEAGUE_LABELS.get(league, league.capitalize())
    league_icon  = LEAGUE_EMOJI.get(league, "🏅")

    # XP прогресс
    xp_cur  = xp - xp_for_level(level)
    xp_need = xp_for_level(level + 1) - xp_for_level(level)
    bar_len  = 10
    filled   = min(bar_len, round(xp_cur / xp_need * bar_len)) if xp_need else bar_len
    xp_bar   = "█" * filled + "░" * (bar_len - filled)

    # Топ привычка по стрику
    top_habit = max(habits, key=lambda h: h.streak_current or 0) if habits else None

    name = user.name or "Пользователь"

    lines = [
        f"━━━━━━━━━━━━━━━━",
        f"  <b>OneStep</b> · Карточка игрока",
        f"━━━━━━━━━━━━━━━━",
        f"",
        f"👤 <b>{name}</b>",
        f"{league_icon} {league_label}  ·  Ур. {level}",
        f"",
        f"<code>[{xp_bar}]</code>  {xp_cur}/{xp_need} XP",
        f"",
        f"━━━━━━━━━━━━━━━━",
        f"",
        f"🔥 Текущий стрик:   <b>{cur_streak} дн.</b>",
        f"🏆 Рекорд стрика:   <b>{best_streak} дн.</b>",
        f"📅 Выполнено за 30д: <b>{done_30}</b>",
        f"✅ Задач выполнено:  <b>{tasks_total}</b>",
    ]

    if top_habit and top_habit.streak_current:
        lines += [
            f"",
            f"🥇 Топ привычка:",
            f"   <b>{top_habit.action}</b>  🔥{top_habit.streak_current}",
        ]

    if user.archetype:
        from app.services.dna_service import ARCHETYPES
        a = ARCHETYPES.get(user.archetype, {})
        lines += [
            f"",
            f"🧬 Архетип: <b>{a.get('name', user.archetype)}</b>",
        ]

    lines += [
        f"",
        f"━━━━━━━━━━━━━━━━",
        f"<i>OneStep · t.me/onestep_bot</i>",
    ]

    return "\n".join(lines)


def kb_card(is_public: bool):
    b = InlineKeyboardBuilder()
    b.button(text="🔄 Обновить",          callback_data="card:refresh")
    b.button(text="👥 Поделиться",        callback_data="card:share")
    if not is_public:
        b.button(text="🌐 Открыть профиль", callback_data="card:go_public")
    else:
        b.button(text="🔒 Закрыть профиль", callback_data="card:go_private")
    b.button(text="🧬 ДНК анализ",        callback_data="dna:compute")
    b.button(text="◀️ Меню",              callback_data="back:main")
    b.adjust(2, 1, 1, 1)
    return b.as_markup()


@router.message(Command("card"))
async def cmd_card(message: Message) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await message.answer("Сначала /start"); return
        text = await _build_card_text(user, session)

    await message.answer(text, reply_markup=kb_card(user.is_public), parse_mode="HTML")


@router.callback_query(F.data == "card:refresh")
async def card_refresh(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        text = await _build_card_text(user, session)

    await callback.message.edit_text(text, reply_markup=kb_card(user.is_public), parse_mode="HTML")
    await callback.answer("Обновлено!")


@router.callback_query(F.data == "card:share")
async def card_share(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        text = await _build_card_text(user, session)

    # Пересылаем карточку самому себе с кнопкой «Переслать»
    share_text = text + "\n\n<i>Отправь это сообщение друзьям!</i>"
    b = InlineKeyboardBuilder()
    b.button(text="📲 Начать в OneStep", url="https://t.me/onestep_bot?start=card")
    await callback.message.answer(share_text, reply_markup=b.as_markup(), parse_mode="HTML")
    await callback.answer("Карточка готова — перешли друзьям!")


@router.callback_query(F.data == "card:go_public")
async def card_go_public(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        user.is_public = True
        if not user.public_handle:
            user.public_handle = f"user{user.telegram_id}"
        await session.commit()

    await callback.answer("✅ Профиль открыт — тебя видят в поиске!", show_alert=True)
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        text = await _build_card_text(user, session)
    await callback.message.edit_text(text, reply_markup=kb_card(True), parse_mode="HTML")


@router.callback_query(F.data == "card:go_private")
async def card_go_private(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        user.is_public = False
        await session.commit()
    await callback.answer("🔒 Профиль скрыт", show_alert=True)
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        text = await _build_card_text(user, session)
    await callback.message.edit_text(text, reply_markup=kb_card(False), parse_mode="HTML")