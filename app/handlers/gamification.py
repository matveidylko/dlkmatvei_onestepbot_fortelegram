"""
gamification.py — Хендлер геймификации

Экраны:
- /level или menu:level  — профиль уровня: XP, прогресс, звание
- Лиги: текущая лига, топ лиги, прогресс к следующей
- Сезонные челленджи: список, прогресс, награды
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User, SeasonChallenge
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.services.gamification import (
    xp_progress, get_level_title, LEAGUE_LABELS, LEAGUE_ICONS,
    LEAGUE_THRESHOLDS, LEAGUES, current_season,
    get_or_create_season_challenges, get_league_leaderboard,
    level_from_xp,
)

router = Router()


def kb_level_menu():
    b = InlineKeyboardBuilder()
    b.button(text="🏆 Моя лига",          callback_data="level:league")
    b.button(text="🎯 Сезон",             callback_data="level:season")
    b.button(text="🏅 Достижения",        callback_data="menu:achievements")
    b.button(text="◀️ Меню",              callback_data="back:main")
    b.adjust(2, 2)
    return b.as_markup()


def kb_league_menu(league: str):
    b = InlineKeyboardBuilder()
    b.button(text="🏆 Топ лиги",          callback_data=f"level:leaderboard:{league}")
    b.button(text="◀️ Назад",             callback_data="level:main")
    b.adjust(2)
    return b.as_markup()


def _xp_bar(current: int, total: int, width: int = 12) -> str:
    pct   = current / total if total > 0 else 0
    filled = round(pct * width)
    return "█" * filled + "░" * (width - filled)


# ─── Главный экран уровня ────────────────────────────────────────────────────

@router.message(Command("level"))
async def cmd_level(message: Message) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
    if not user:
        await message.answer("Сначала /start"); return
    text = await _build_level_card(user)
    await message.answer(text, reply_markup=kb_level_menu(), parse_mode="HTML")


@router.callback_query(F.data == "menu:level")
@router.callback_query(F.data == "level:main")
async def menu_level(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
    if not user:
        await callback.answer(); return
    text = await _build_level_card(user)
    await callback.message.edit_text(text, reply_markup=kb_level_menu(), parse_mode="HTML")
    await callback.answer()


async def _build_level_card(user: User) -> str:
    level, xp_in, xp_to = xp_progress(user.xp or 0)
    bar    = _xp_bar(xp_in, xp_to)
    title  = get_level_title(level)
    league = LEAGUE_LABELS.get(user.league or "bronze", "🥉 Бронза")
    icon   = LEAGUE_ICONS.get(user.league or "bronze", "🥉")

    # Прогресс к следующей лиге
    cur_league_idx = LEAGUES.index(user.league or "bronze")
    if cur_league_idx < len(LEAGUES) - 1:
        next_league     = LEAGUES[cur_league_idx + 1]
        next_threshold  = LEAGUE_THRESHOLDS[next_league]
        cur_threshold   = LEAGUE_THRESHOLDS[user.league or "bronze"]
        league_progress = user.season_xp - cur_threshold
        league_needed   = next_threshold - cur_threshold
        league_bar      = _xp_bar(league_progress, league_needed, 10)
        league_line = (
            f"\n{league_bar}  {league_progress}/{league_needed} XP\n"
            f"<i>до {LEAGUE_LABELS[next_league]}</i>"
        )
    else:
        league_line = "\n<i>Максимальная лига!</i>"

    season = current_season()

    return (
        f"{icon} <b>{title}  ·  Уровень {level}</b>\n\n"
        f"✨ Всего XP: <b>{user.xp:,}</b>\n"
        f"<code>{bar}</code>  {xp_in}/{xp_to}\n"
        f"<i>до уровня {level+1}</i>\n\n"
        f"🏆 Лига: <b>{league}</b>\n"
        f"📅 Сезон: <code>{season}</code>  ·  {user.season_xp} XP{league_line}"
    )


# ─── Экран лиги ──────────────────────────────────────────────────────────────

@router.callback_query(F.data == "level:league")
async def show_league(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
    if not user:
        await callback.answer(); return

    league = user.league or "bronze"
    label  = LEAGUE_LABELS[league]

    lines = [f"🏆 <b>{label}</b>\n", f"Твой season XP: <b>{user.season_xp}</b>\n"]
    for i, lg in enumerate(LEAGUES):
        threshold = LEAGUE_THRESHOLDS[lg]
        icon = LEAGUE_ICONS[lg]
        mark = " ← ты" if lg == league else ""
        lines.append(f"  {icon} {LEAGUE_LABELS[lg]}: {threshold} XP{mark}")

    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=kb_league_menu(league),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("level:leaderboard:"))
async def show_leaderboard(callback: CallbackQuery) -> None:
    league = callback.data.split(":")[2]
    async with async_session_factory() as session:
        board = await get_league_leaderboard(session, league, limit=10)
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        me = r.scalar_one_or_none()

    label = LEAGUE_LABELS.get(league, league)
    lines = [f"🏆 <b>Топ {label}</b>\n"]

    medals = ["🥇", "🥈", "🥉"]
    for i, u in enumerate(board):
        prefix = medals[i] if i < 3 else f"{i+1}."
        me_mark = " ← ты" if me and u["name"] == (me.name or me.username) else ""
        lines.append(f"{prefix} <b>{u['name']}</b>  {u['xp']} XP  Ур.{u['level']}{me_mark}")

    if not board:
        lines.append("<i>В этой лиге пока нет игроков</i>")

    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад", callback_data="level:league")
    await callback.message.edit_text(
        "\n".join(lines), reply_markup=b.as_markup(), parse_mode="HTML"
    )
    await callback.answer()


# ─── Сезонные челленджи ──────────────────────────────────────────────────────

@router.callback_query(F.data == "level:season")
async def show_season(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        challenges = await get_or_create_season_challenges(session, user)

    season = current_season()
    lines = [f"🎯 <b>Сезон {season}</b>\n"]

    for ch in challenges:
        pct  = round(ch.current / ch.target * 100) if ch.target else 0
        bar  = _xp_bar(ch.current, ch.target, 10)
        done = "✅" if ch.is_done else "🔄"
        lines.append(
            f"\n{done} <b>{ch.title}</b>\n"
            f"<code>{bar}</code>  {ch.current}/{ch.target}\n"
            f"<i>Награда: {ch.xp_reward} XP</i>"
        )

    total_done = sum(1 for c in challenges if c.is_done)
    lines.append(f"\n\n📊 Выполнено: {total_done}/{len(challenges)}")

    b = InlineKeyboardBuilder()
    b.button(text="🔄 Обновить",  callback_data="level:season")
    b.button(text="◀️ Назад",     callback_data="level:main")
    b.adjust(2)

    await callback.message.edit_text(
        "\n".join(lines), reply_markup=b.as_markup(), parse_mode="HTML"
    )
    await callback.answer()