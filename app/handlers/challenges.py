"""
challenges.py — Публичные челленджи

Пользователь создаёт челлендж → получает invite-код → зовёт друзей.
Все участники видят общий прогресс и лидерборд.

Флоу:
  /challenge или menu:challenges
  → Создать / Найти по коду / Мои активные
  → Создание: название, описание, метрика, дней
  → Получить invite-код → поделиться
  → Вступить по коду → привязать привычку
  → Ежедневный прогресс считается автоматически
"""
import random
import string
from datetime import date as date_type, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select

from app.database.models import (
    ChallengeParticipant, Habit, PublicChallenge, User
)
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.utils.safe_parse import cb_int

router = Router()

METRICS = {
    "days":    ("📅 Дней подряд",    "Выполнять привычку N дней подряд"),
    "count":   ("🔢 Количество раз", "Выполнить привычку N раз за период"),
    "minutes": ("⏱ Минут фокуса",   "Набрать N минут фокус-сессий"),
}

DURATION_OPTIONS = [7, 14, 21, 30, 60]


class ChallengeStates(StatesGroup):
    entering_title   = State()
    entering_desc    = State()
    choosing_metric  = State()
    choosing_target  = State()
    choosing_days    = State()
    entering_code    = State()      # вступление по коду
    choosing_habit   = State()      # привязка привычки


# ─── Утилиты ─────────────────────────────────────────────────────────────────

def _gen_code(length: int = 8) -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=length))


def _progress_bar(current: int, target: int, width: int = 10) -> str:
    filled = min(width, round(current / target * width)) if target else 0
    return "█" * filled + "░" * (width - filled)


# ─── Клавиатуры ──────────────────────────────────────────────────────────────

def kb_challenges_main(has_active: bool = False):
    b = InlineKeyboardBuilder()
    b.button(text="✨ Создать челлендж",    callback_data="ch:create")
    b.button(text="🔗 Вступить по коду",    callback_data="ch:join")
    b.button(text="🏆 Популярные",          callback_data="ch:popular")
    if has_active:
        b.button(text="📊 Мои челленджи",   callback_data="ch:mine")
    b.button(text="◀️ Меню",               callback_data="back:main")
    b.adjust(1)
    return b.as_markup()


def kb_challenge_view(ch_id: int, is_creator: bool, is_participant: bool):
    b = InlineKeyboardBuilder()
    if not is_participant:
        b.button(text="✅ Вступить",         callback_data=f"ch_join:{ch_id}")
    b.button(text="🏆 Лидерборд",            callback_data=f"ch_lb:{ch_id}")
    if is_creator:
        b.button(text="🔗 Поделиться кодом", callback_data=f"ch_share:{ch_id}")
        b.button(text="🗑 Удалить",          callback_data=f"ch_delete:{ch_id}")
    b.button(text="◀️ Назад",               callback_data="ch:popular")
    b.adjust(1)
    return b.as_markup()


def kb_metrics():
    b = InlineKeyboardBuilder()
    for key, (label, _) in METRICS.items():
        b.button(text=label, callback_data=f"ch_metric:{key}")
    b.button(text="❌ Отмена", callback_data="menu:challenges")
    b.adjust(1)
    return b.as_markup()


def kb_duration():
    b = InlineKeyboardBuilder()
    for d in DURATION_OPTIONS:
        b.button(text=f"{d} дней", callback_data=f"ch_days:{d}")
    b.button(text="❌ Отмена", callback_data="menu:challenges")
    b.adjust(3, 2, 1)
    return b.as_markup()


# ─── Главный экран ────────────────────────────────────────────────────────────

@router.message(Command("challenge"))
@router.message(Command("challenges"))
async def cmd_challenges(message: Message) -> None:
    await _show_main(message, is_msg=True)


@router.callback_query(F.data == "menu:challenges")
async def menu_challenges(callback: CallbackQuery) -> None:
    await _show_main(callback)
    await callback.answer()


async def _show_main(event, is_msg: bool = False) -> None:
    tg_id = event.from_user.id
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == tg_id))
        user = r.scalar_one_or_none()
        has_active = False
        if user:
            part_r = await session.execute(
                select(ChallengeParticipant).where(
                    ChallengeParticipant.user_id == user.id,
                    ChallengeParticipant.is_done == False,
                )
            )
            has_active = bool(list(part_r.scalars()))

    text = (
        "🎯 <b>Публичные челленджи</b>\n\n"
        "Создай челлендж, поделись кодом с друзьями и соревнуйтесь вместе!\n\n"
        "• Победители получают <b>×2 XP</b> бонус\n"
        "• Прогресс всех участников виден в реальном времени\n"
        "• Можно привязать любую свою привычку"
    )
    kb = kb_challenges_main(has_active)
    if is_msg:
        await event.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        await event.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


# ─── Создание челленджа ───────────────────────────────────────────────────────

@router.callback_query(F.data == "ch:create")
async def ch_create_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text(
        "✨ <b>Новый челлендж</b>\n\n"
        "<b>Шаг 1/4</b> — Придумай название:\n"
        "<i>Например: «30 дней без соцсетей» или «Утренняя пробежка»</i>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardBuilder().button(
            text="❌ Отмена", callback_data="menu:challenges"
        ).as_markup()
    )
    await state.set_state(ChallengeStates.entering_title)
    await callback.answer()


@router.message(ChallengeStates.entering_title)
async def ch_enter_title(message: Message, state: FSMContext) -> None:
    title = message.text.strip()[:80]
    await state.update_data(title=title)
    await message.answer(
        f"✅ Название: <b>{title}</b>\n\n"
        f"<b>Шаг 2/4</b> — Опиши челлендж (или отправь <code>-</code> чтобы пропустить):",
        parse_mode="HTML",
        reply_markup=InlineKeyboardBuilder().button(
            text="❌ Отмена", callback_data="menu:challenges"
        ).as_markup()
    )
    await state.set_state(ChallengeStates.entering_desc)


@router.message(ChallengeStates.entering_desc)
async def ch_enter_desc(message: Message, state: FSMContext) -> None:
    desc = None if message.text.strip() == "-" else message.text.strip()[:300]
    await state.update_data(desc=desc)
    await message.answer(
        f"<b>Шаг 3/4</b> — Что считаем?\n",
        reply_markup=kb_metrics(),
        parse_mode="HTML"
    )
    await state.set_state(ChallengeStates.choosing_metric)


@router.callback_query(ChallengeStates.choosing_metric, F.data.startswith("ch_metric:"))
async def ch_choose_metric(callback: CallbackQuery, state: FSMContext) -> None:
    metric = callback.data.split(":")[1]
    label, _ = METRICS.get(metric, ("?", "?"))
    await state.update_data(metric=metric)

    data = await state.get_data()
    # Для метрики "days" target = duration, для остальных отдельный выбор
    if metric == "days":
        await callback.message.edit_text(
            f"<b>Шаг 4/4</b> — Сколько дней длится челлендж?",
            reply_markup=kb_duration(),
            parse_mode="HTML"
        )
        await state.set_state(ChallengeStates.choosing_days)
    else:
        # Спросить target отдельно
        await callback.message.edit_text(
            f"Метрика: <b>{label}</b>\n\n"
            f"Введи цель (число):\n"
            f"<i>Например: 50 раз, 300 минут</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardBuilder().button(
                text="❌ Отмена", callback_data="menu:challenges"
            ).as_markup()
        )
        await state.set_state(ChallengeStates.choosing_target)
    await callback.answer()


@router.message(ChallengeStates.choosing_target)
async def ch_enter_target(message: Message, state: FSMContext) -> None:
    try:
        target = max(1, min(9999, int(message.text.strip())))
    except ValueError:
        await message.answer("Введи число:"); return
    await state.update_data(target=target)
    await message.answer(
        "Длительность челленджа:",
        reply_markup=kb_duration()
    )
    await state.set_state(ChallengeStates.choosing_days)


@router.callback_query(ChallengeStates.choosing_days, F.data.startswith("ch_days:"))
async def ch_choose_days(callback: CallbackQuery, state: FSMContext) -> None:
    days = cb_int(callback.data, 1, default=21)
    data = await state.get_data()
    target = data.get("target", days)  # для "days" target = duration
    if data.get("metric") == "days":
        target = days

    await state.clear()

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return

        today = date_type.today()
        code  = _gen_code()
        # Убеждаемся что код уникальный
        for _ in range(5):
            exists = await session.execute(
                select(PublicChallenge).where(PublicChallenge.invite_code == code)
            )
            if not exists.scalar_one_or_none():
                break
            code = _gen_code()

        ch = PublicChallenge(
            creator_id=user.id,
            title=data["title"],
            description=data.get("desc"),
            metric=data["metric"],
            target=target,
            days_total=days,
            invite_code=code,
            starts_at=today,
            ends_at=today + timedelta(days=days),
            participant_count=1,
        )
        session.add(ch)
        await session.flush()

        # Создатель автоматически участник
        part = ChallengeParticipant(
            challenge_id=ch.id,
            user_id=user.id,
            progress=0,
        )
        session.add(part)
        await session.commit()
        ch_id = ch.id

    metric_label = METRICS.get(data["metric"], ("?","?"))[0]
    b = InlineKeyboardBuilder()
    b.button(text="🔗 Поделиться кодом",   callback_data=f"ch_share:{ch_id}")
    b.button(text="📊 Мои челленджи",      callback_data="ch:mine")
    b.button(text="◀️ Меню",              callback_data="back:main")
    b.adjust(1)

    await callback.message.edit_text(
        f"🎉 <b>Челлендж создан!</b>\n\n"
        f"📌 <b>{data['title']}</b>\n"
        f"📏 Метрика: {metric_label} · Цель: {target}\n"
        f"📅 Длительность: {days} дней\n\n"
        f"🔑 Код приглашения: <code>{code}</code>\n\n"
        f"<i>Поделись кодом с друзьями — они вступят через /challenge</i>",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Поделиться кодом ────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("ch_share:"))
async def ch_share(callback: CallbackQuery) -> None:
    ch_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        ch = await session.get(PublicChallenge, ch_id)
    if not ch:
        await callback.answer("Не найдено"); return

    b = InlineKeyboardBuilder()
    b.button(
        text="📲 Вступить в челлендж",
        url=f"https://t.me/onestep_bot?start=ch_{ch.invite_code}"
    )
    await callback.message.answer(
        f"🔗 <b>Приглашение в челлендж</b>\n\n"
        f"🎯 <b>{ch.title}</b>\n"
        f"📅 {ch.days_total} дней · до {ch.ends_at.strftime('%d.%m.%Y')}\n\n"
        f"Код: <code>{ch.invite_code}</code>\n\n"
        f"Отправь это сообщение друзьям или поделись кнопкой ниже 👇",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Вступить по коду ────────────────────────────────────────────────────────

@router.callback_query(F.data == "ch:join")
async def ch_join_start(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text(
        "🔗 <b>Вступить по коду</b>\n\nВведи код приглашения:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardBuilder().button(
            text="❌ Отмена", callback_data="menu:challenges"
        ).as_markup()
    )
    await state.set_state(ChallengeStates.entering_code)
    await callback.answer()


@router.message(ChallengeStates.entering_code)
async def ch_enter_code(message: Message, state: FSMContext) -> None:
    code = message.text.strip().upper()
    async with async_session_factory() as session:
        r  = await session.execute(
            select(PublicChallenge).where(PublicChallenge.invite_code == code)
        )
        ch = r.scalar_one_or_none()

        if not ch:
            await message.answer(
                "❌ Код не найден. Проверь и попробуй снова:",
                reply_markup=InlineKeyboardBuilder().button(
                    text="❌ Отмена", callback_data="menu:challenges"
                ).as_markup()
            )
            return

        # Проверяем не участник ли уже
        r2   = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r2.scalar_one_or_none()

        already_r = await session.execute(
            select(ChallengeParticipant).where(
                ChallengeParticipant.challenge_id == ch.id,
                ChallengeParticipant.user_id      == user.id,
            )
        )
        if already_r.scalar_one_or_none():
            await state.clear()
            await message.answer(
                "✅ Ты уже участвуешь в этом челлендже!",
                reply_markup=InlineKeyboardBuilder().button(
                    text="📊 Мои челленджи", callback_data="ch:mine"
                ).as_markup()
            )
            return

        await state.update_data(ch_id=ch.id, ch_title=ch.title)

        # Предлагаем привязать привычку
        habits_r = await session.execute(
            select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        )
        habits = list(habits_r.scalars())

    await state.clear()

    if ch.metric == "days" and habits:
        b = InlineKeyboardBuilder()
        for h in habits[:8]:
            b.button(
                text=f"🔥 {h.action[:30]} (стрик {h.streak_current})",
                callback_data=f"ch_bind:{ch.id}:{h.id}"
            )
        b.button(text="➕ Без привязки", callback_data=f"ch_bind:{ch.id}:0")
        b.adjust(1)
        await message.answer(
            f"🎯 <b>{ch.title}</b>\n\n"
            f"Привяжи привычку для автоматического трекинга прогресса:",
            reply_markup=b.as_markup(),
            parse_mode="HTML"
        )
    else:
        await _do_join(message, ch.id, user_tg_id=message.from_user.id, habit_id=None)


@router.callback_query(F.data.startswith("ch_bind:"))
async def ch_bind_habit(callback: CallbackQuery) -> None:
    parts    = callback.data.split(":")
    ch_id    = int(parts[1]) if len(parts) > 1 else 0
    habit_id = int(parts[2]) if len(parts) > 2 and parts[2] != "0" else None
    if not ch_id:
        await callback.answer("Ошибка данных", show_alert=True); return
    await _do_join(callback.message, ch_id, callback.from_user.id, habit_id, edit=True)
    await callback.answer()


async def _do_join(
    message, ch_id: int, user_tg_id: int,
    habit_id: int | None, edit: bool = False
) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == user_tg_id))
        user = r.scalar_one_or_none()
        ch   = await session.get(PublicChallenge, ch_id)
        if not user or not ch:
            return

        part = ChallengeParticipant(
            challenge_id=ch_id, user_id=user.id,
            habit_id=habit_id, progress=0,
        )
        session.add(part)
        ch.participant_count = (ch.participant_count or 0) + 1
        await session.commit()

    b = InlineKeyboardBuilder()
    b.button(text="📊 Прогресс",       callback_data=f"ch_view:{ch_id}")
    b.button(text="🏆 Лидерборд",      callback_data=f"ch_lb:{ch_id}")
    b.button(text="◀️ Меню",          callback_data="back:main")
    b.adjust(2, 1)

    text = (
        f"🎉 <b>Ты в деле!</b>\n\n"
        f"Челлендж: <b>{ch.title}</b>\n"
        f"До: {ch.ends_at.strftime('%d.%m.%Y')}\n"
        f"Участников: {ch.participant_count}\n\n"
        f"{'Привычка привязана — прогресс считается автоматически!' if habit_id else 'Обновляй прогресс вручную каждый день.'}"
    )
    if edit:
        await message.edit_text(text, reply_markup=b.as_markup(), parse_mode="HTML")
    else:
        await message.answer(text, reply_markup=b.as_markup(), parse_mode="HTML")


# ─── Лидерборд челленджа ─────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("ch_lb:"))
async def ch_leaderboard(callback: CallbackQuery) -> None:
    ch_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        ch = await session.get(PublicChallenge, ch_id)
        if not ch:
            await callback.answer("Не найдено"); return

        parts_r = await session.execute(
            select(ChallengeParticipant, User)
            .join(User, User.id == ChallengeParticipant.user_id)
            .where(ChallengeParticipant.challenge_id == ch_id)
            .order_by(ChallengeParticipant.progress.desc())
            .limit(10)
        )
        rows = list(parts_r.all())

    medals = ["🥇","🥈","🥉"] + ["4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣","🔟"]
    lines  = [f"🏆 <b>{ch.title}</b> — Лидерборд\n"]

    for i, (part, user) in enumerate(rows):
        bar  = _progress_bar(part.progress, ch.target, 8)
        pct  = round(part.progress / ch.target * 100) if ch.target else 0
        done = "✅" if part.is_done else ""
        lines.append(
            f"{medals[i]} {user.name or 'Игрок'} {done}\n"
            f"   <code>{bar}</code> {part.progress}/{ch.target} ({pct}%)"
        )

    if not rows:
        lines.append("Пока нет участников.")

    b = InlineKeyboardBuilder()
    b.button(text="🔄 Обновить",  callback_data=f"ch_lb:{ch_id}")
    b.button(text="◀️ Назад",    callback_data="ch:mine")
    b.adjust(2)

    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Мои челленджи ───────────────────────────────────────────────────────────

@router.callback_query(F.data == "ch:mine")
async def ch_mine(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return

        parts_r = await session.execute(
            select(ChallengeParticipant, PublicChallenge)
            .join(PublicChallenge, PublicChallenge.id == ChallengeParticipant.challenge_id)
            .where(ChallengeParticipant.user_id == user.id)
            .order_by(ChallengeParticipant.joined_at.desc())
            .limit(8)
        )
        rows = list(parts_r.all())

    if not rows:
        await callback.answer("Нет активных челленджей", show_alert=True); return

    b = InlineKeyboardBuilder()
    for part, ch in rows:
        bar  = _progress_bar(part.progress, ch.target, 6)
        done = "✅" if part.is_done else "🔥"
        b.button(
            text=f"{done} {ch.title[:22]} {bar}",
            callback_data=f"ch_view:{ch.id}"
        )
    b.button(text="◀️ Назад", callback_data="menu:challenges")
    b.adjust(1)

    await callback.message.edit_text(
        "📊 <b>Мои челленджи</b>",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Просмотр челленджа ──────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("ch_view:"))
async def ch_view(callback: CallbackQuery) -> None:
    ch_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        ch = await session.get(PublicChallenge, ch_id)
        if not ch:
            await callback.answer("Не найдено"); return

        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()

        part_r = await session.execute(
            select(ChallengeParticipant).where(
                ChallengeParticipant.challenge_id == ch_id,
                ChallengeParticipant.user_id      == user.id,
            )
        ) if user else None
        part = part_r.scalar_one_or_none() if part_r else None

        creator_r = await session.execute(select(User).where(User.id == ch.creator_id))
        creator   = creator_r.scalar_one_or_none()

    days_left = max(0, (ch.ends_at - date_type.today()).days)
    bar = _progress_bar(part.progress if part else 0, ch.target)
    metric_label = METRICS.get(ch.metric, ("?","?"))[0]
    is_creator = creator and user and creator.id == user.id

    await callback.message.edit_text(
        f"🎯 <b>{ch.title}</b>\n"
        + (f"\n<i>{ch.description}</i>\n" if ch.description else "\n") +
        f"\n{metric_label} · Цель: {ch.target}"
        f"\n📅 Осталось: {days_left} дн. · 👥 {ch.participant_count} участников\n\n"
        + (f"Мой прогресс:\n<code>{bar}</code>  {part.progress if part else 0}/{ch.target}\n" if part else "") +
        f"\n🔑 Код: <code>{ch.invite_code}</code>",
        reply_markup=kb_challenge_view(
            ch_id,
            is_creator=bool(is_creator),
            is_participant=bool(part)
        ),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Популярные ──────────────────────────────────────────────────────────────

@router.callback_query(F.data == "ch:popular")
async def ch_popular(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        pop_r = await session.execute(
            select(PublicChallenge)
            .where(
                PublicChallenge.is_public == True,
                PublicChallenge.ends_at  >= date_type.today(),
            )
            .order_by(PublicChallenge.participant_count.desc())
            .limit(8)
        )
        challenges = list(pop_r.scalars())

    if not challenges:
        b = InlineKeyboardBuilder()
        b.button(text="✨ Создать первый!", callback_data="ch:create")
        b.button(text="◀️ Назад",          callback_data="menu:challenges")
        b.adjust(1)
        await callback.message.edit_text(
            "😔 Пока нет публичных челленджей. Создай первый!",
            reply_markup=b.as_markup()
        )
        await callback.answer(); return

    b = InlineKeyboardBuilder()
    for ch in challenges:
        b.button(
            text=f"🎯 {ch.title[:28]} · 👥{ch.participant_count}",
            callback_data=f"ch_view:{ch.id}"
        )
    b.button(text="◀️ Назад", callback_data="menu:challenges")
    b.adjust(1)

    await callback.message.edit_text(
        "🔥 <b>Популярные челленджи</b>",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Удаление ────────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("ch_delete:"))
async def ch_delete(callback: CallbackQuery) -> None:
    ch_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        ch   = await session.get(PublicChallenge, ch_id)
        if ch and user and ch.creator_id == user.id:
            await session.delete(ch)
            await session.commit()
            await callback.answer("Челлендж удалён", show_alert=True)
        else:
            await callback.answer("Нет прав или не найдено", show_alert=True)
            return
    await _show_main(callback)