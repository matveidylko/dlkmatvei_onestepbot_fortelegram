"""
social.py — Социальный профиль, сравнение, ДНК анализ

/social — найти пользователей, сравнить с другом
/dna    — запросить свой ДНК-анализ
card:share — поделиться карточкой
"""
from datetime import date as date_type, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select

from app.database.models import Habit, HabitLog, User
from app.database.session import async_session_factory
from app.services.dna_service import compute_dna, format_dna_card, ARCHETYPES
from app.services.gamification import LEAGUE_LABELS
from app.utils.safe_parse import cb_int

router = Router()

LEAGUE_EMOJI = {"bronze": "🥉", "silver": "🥈", "gold": "🥇", "diamond": "💎", "legend": "👑"}


class SocialStates(StatesGroup):
    searching = State()


# ── ДНК анализ ────────────────────────────────────────────────────────────────

@router.message(Command("dna"))
async def cmd_dna(message: Message) -> None:
    await _run_dna(message, is_msg=True)


@router.callback_query(F.data == "dna:compute")
async def cb_dna(callback: CallbackQuery) -> None:
    await callback.message.answer("🧬 Анализирую 30 дней данных…")
    await callback.answer()
    await _run_dna(callback.message, is_msg=False, tg_id=callback.from_user.id)


async def _run_dna(event, is_msg: bool, tg_id: int = None) -> None:
    tg_id = tg_id or event.from_user.id
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == tg_id))
        user = r.scalar_one_or_none()
        if not user:
            await event.answer("Сначала /start"); return

        # Нужно минимум 7 дней данных
        d7 = date_type.today() - timedelta(days=6)
        habits_r = await session.execute(
            select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        )
        habits = list(habits_r.scalars())
        if not habits:
            await event.answer("Добавь привычки и собирай данные минимум 7 дней."); return

        dna = await compute_dna(session, user)

        # Сохраняем архетип
        user.archetype       = dna["archetype"]
        user.peak_hours      = ",".join(str(h) for h in dna["peak_hours"])
        user.dna_computed_at = date_type.today()
        await session.commit()

    text = format_dna_card(dna)

    b = InlineKeyboardBuilder()
    b.button(text="📱 Моя карточка",      callback_data="card:refresh")
    b.button(text="🔄 Пересчитать",       callback_data="dna:compute")
    b.button(text="👥 Найти похожих",     callback_data=f"social:find_archetype:{dna['archetype']}")
    b.button(text="◀️ Меню",             callback_data="back:main")
    b.adjust(2, 1, 1)

    if is_msg:
        await event.answer(text, reply_markup=b.as_markup(), parse_mode="HTML")
    else:
        await event.answer(text, reply_markup=b.as_markup(), parse_mode="HTML")


# ── Найти похожих по архетипу ────────────────────────────────────────────────

@router.callback_query(F.data.startswith("social:find_archetype:"))
async def find_by_archetype(callback: CallbackQuery) -> None:
    archetype = callback.data.split(":")[2]
    info      = ARCHETYPES.get(archetype, {})

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        me   = r.scalar_one_or_none()
        # Топ публичных пользователей с тем же архетипом
        others_r = await session.execute(
            select(User).where(
                User.archetype  == archetype,
                User.is_public  == True,
                User.id         != (me.id if me else 0),
            ).order_by(User.xp.desc()).limit(5)
        )
        others = list(others_r.scalars())

    if not others:
        await callback.answer(f"Пока нет других {info.get('name','игроков')} с публичным профилем.", show_alert=True)
        return

    b = InlineKeyboardBuilder()
    for u in others:
        league_icon = LEAGUE_EMOJI.get(u.league or "bronze", "🏅")
        b.button(
            text=f"{league_icon} {u.name or 'Игрок'} · Ур.{u.level}  🔥{_best_streak(u)}",
            callback_data=f"social:view:{u.id}"
        )
    b.button(text="◀️ Назад", callback_data="dna:compute")
    b.adjust(1)

    await callback.message.edit_text(
        f"🧬 Другие <b>{info.get('name', archetype)}</b> в OneStep:\n\n"
        f"<i>Публичные профили · сортировка по XP</i>",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ── Просмотр чужого профиля ──────────────────────────────────────────────────

@router.callback_query(F.data.startswith("social:view:"))
async def view_profile(callback: CallbackQuery) -> None:
    user_id = cb_int(callback.data, 2)

    async with async_session_factory() as session:
        target = await session.get(User, user_id)
        if not target or not target.is_public:
            await callback.answer("Профиль скрыт", show_alert=True); return

        # Статистика target
        habits_r = await session.execute(
            select(Habit).where(Habit.user_id == target.id, Habit.is_active == True)
        )
        habits = list(habits_r.scalars())
        best_streak = max((h.streak_best or 0) for h in habits) if habits else 0
        cur_streak  = max((h.streak_current or 0) for h in habits) if habits else 0

        done_r = await session.execute(
            select(func.count(HabitLog.id)).where(
                HabitLog.habit_id.in_([h.id for h in habits]),
                HabitLog.date      >= date_type.today() - timedelta(days=29),
                HabitLog.completed == True,
            )
        )
        done_30 = done_r.scalar() or 0

        # Мои данные для сравнения
        r  = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        me = r.scalar_one_or_none()
        my_habits_r = await session.execute(
            select(Habit).where(Habit.user_id == me.id, Habit.is_active == True)
        ) if me else None
        my_habits    = list(my_habits_r.scalars()) if my_habits_r else []
        my_streak    = max((h.streak_current or 0) for h in my_habits) if my_habits else 0
        my_done_30_r = await session.execute(
            select(func.count(HabitLog.id)).where(
                HabitLog.habit_id.in_([h.id for h in my_habits]),
                HabitLog.date      >= date_type.today() - timedelta(days=29),
                HabitLog.completed == True,
            )
        ) if my_habits else None
        my_done_30 = my_done_30_r.scalar() if my_done_30_r else 0

    league_icon  = LEAGUE_EMOJI.get(target.league or "bronze", "🏅")
    archetype_line = ""
    if target.archetype:
        a = ARCHETYPES.get(target.archetype, {})
        archetype_line = f"\n🧬 Архетип: <b>{a.get('name', target.archetype)}</b>"

    def cmp(my_val, their_val, label):
        if my_val > their_val:   return f"<b>ты впереди</b> ({my_val} vs {their_val})"
        elif my_val < their_val: return f"<b>они впереди</b> ({their_val} vs {my_val})"
        else:                    return f"<b>равно</b> ({my_val})"

    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад", callback_data="back:main")

    await callback.message.edit_text(
        f"{league_icon} <b>{target.name or 'Игрок'}</b>  ·  Ур.{target.level}{archetype_line}\n\n"
        f"🔥 Текущий стрик: <b>{cur_streak} дн.</b>\n"
        f"🏆 Рекорд: <b>{best_streak} дн.</b>\n"
        f"📅 За 30 дней: <b>{done_30} выполнений</b>\n\n"
        f"<b>Сравнение с тобой:</b>\n"
        f"🔥 Стрик: {cmp(my_streak, cur_streak, 'стрик')}\n"
        f"📅 30 дней: {cmp(my_done_30 or 0, done_30, 'выполнений')}\n"
        f"⭐️ XP: {cmp(me.xp if me else 0, target.xp or 0, 'XP')}",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ── Поиск по нику ─────────────────────────────────────────────────────────────

@router.message(Command("social"))
async def cmd_social(message: Message, state: FSMContext) -> None:
    b = InlineKeyboardBuilder()
    b.button(text="🧬 Мой ДНК",         callback_data="dna:compute")
    b.button(text="📱 Моя карточка",    callback_data="card:refresh")
    b.button(text="🏆 Топ недели",       callback_data="social:top")
    b.button(text="◀️ Меню",            callback_data="back:main")
    b.adjust(2, 1, 1)
    await message.answer(
        "👥 <b>Социальное</b>\n\n"
        "Публичные профили, сравнение с другими игроками и ДНК-анализ.\n\n"
        "Напиши <b>@никнейм</b> чтобы найти человека, или используй кнопки:",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "social:top")
async def social_top(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        top_r = await session.execute(
            select(User).where(User.is_public == True)
            .order_by(User.xp.desc()).limit(10)
        )
        top = list(top_r.scalars())

    if not top:
        await callback.answer("Пока нет публичных профилей.", show_alert=True); return

    lines = ["🏆 <b>Топ-10 игроков недели</b>\n"]
    medals = ["🥇","🥈","🥉"] + ["4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣","🔟"]
    for i, u in enumerate(top):
        league_icon = LEAGUE_EMOJI.get(u.league or "bronze", "🏅")
        archetype_icon = ARCHETYPES.get(u.archetype or "", {}).get("emoji", "")
        lines.append(
            f"{medals[i]} {u.name or 'Игрок'}  "
            f"{league_icon} Ур.{u.level}  ⭐️{u.xp}  {archetype_icon}"
        )

    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад", callback_data="back:main")

    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


def _best_streak(user: User) -> int:
    return user.level or 1