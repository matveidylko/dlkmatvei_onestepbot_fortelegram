"""
bets.py — Режим «Ставки» 🪦

Механика:
1. Пользователь выбирает привычку
2. Ставит N Stars на выполнение X дней подряд
3. Выбирает благотворительную организацию
4. Stars замораживаются (реально снимаются через Stars invoice)
5. Каждый день когда привычка выполнена — прогресс растёт
6. Победа → Stars возвращаются (refund через Telegram API) + бонус XP
7. Проигрыш → Stars уходят на указанную благотворительность (ссылка)

Психология: потеря болит в 2.5× сильнее чем равная прибыль (Канеман).
"""
from datetime import date as date_type, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery, LabeledPrice, Message, PreCheckoutQuery
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import Bet, BetStatus, Habit, HabitLog, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.utils.safe_parse import cb_int

router = Router()


class BetStates(StatesGroup):
    choosing_habit  = State()
    choosing_days   = State()
    choosing_stars  = State()
    choosing_charity = State()
    confirming      = State()


# ─── Благотворительные организации ───────────────────────────────────────────

CHARITIES = {
    "doctors":   ("🏥 Врачи без границ",     "https://www.msf.org/donate"),
    "unicef":    ("🧒 UNICEF",               "https://www.unicef.org/donate"),
    "animals":   ("🐾 Помощь животным",      "https://www.worldanimalprotection.org"),
    "redcross":  ("❤️ Красный Крест",        "https://www.icrc.org/donate"),
    "trees":     ("🌳 Посади дерево",        "https://onetreeplanted.org/donate"),
}

DAYS_OPTIONS   = [3, 5, 7, 14, 21, 30]
STARS_OPTIONS  = [50, 100, 200, 500]


# ─── Клавиатуры ──────────────────────────────────────────────────────────────

def kb_bets_main(has_active: bool = False):
    b = InlineKeyboardBuilder()
    b.button(text="🪦 Новая ставка",      callback_data="bet:new")
    if has_active:
        b.button(text="📊 Мои ставки",    callback_data="bet:list")
    b.button(text="❓ Как это работает",  callback_data="bet:howto")
    b.button(text="◀️ Меню",             callback_data="back:main")
    b.adjust(1)
    return b.as_markup()


def kb_choose_days():
    b = InlineKeyboardBuilder()
    for d in DAYS_OPTIONS:
        label = f"{d} дней" if d > 1 else "1 день"
        b.button(text=label, callback_data=f"bet_days:{d}")
    b.button(text="❌ Отмена", callback_data="bet:main")
    b.adjust(3, 3, 1)
    return b.as_markup()


def kb_choose_stars():
    b = InlineKeyboardBuilder()
    for s in STARS_OPTIONS:
        b.button(text=f"⭐️ {s}", callback_data=f"bet_stars:{s}")
    b.button(text="❌ Отмена", callback_data="bet:main")
    b.adjust(2, 2, 1)
    return b.as_markup()


def kb_choose_charity():
    b = InlineKeyboardBuilder()
    for key, (label, _) in CHARITIES.items():
        b.button(text=label, callback_data=f"bet_charity:{key}")
    b.button(text="❌ Отмена", callback_data="bet:main")
    b.adjust(1)
    return b.as_markup()


def kb_confirm_bet(habit_name: str, days: int, stars: int, charity: str):
    b = InlineKeyboardBuilder()
    b.button(text=f"✅ Ставлю {stars} ⭐️!",  callback_data="bet:confirm")
    b.button(text="❌ Отмена",                callback_data="bet:main")
    b.adjust(1)
    return b.as_markup()


def kb_bet_item(bet_id: int, status: BetStatus):
    b = InlineKeyboardBuilder()
    if status == BetStatus.active:
        b.button(text="🗑 Отменить ставку", callback_data=f"bet_cancel:{bet_id}")
    b.button(text="◀️ Назад", callback_data="bet:list")
    b.adjust(1)
    return b.as_markup()


# ─── Главный экран ────────────────────────────────────────────────────────────

@router.message(Command("bets"))
async def cmd_bets(message: Message) -> None:
    await _show_bets_main(message, is_msg=True)


@router.callback_query(F.data == "menu:bets")
@router.callback_query(F.data == "bet:main")
async def menu_bets(callback: CallbackQuery) -> None:
    await _show_bets_main(callback)
    await callback.answer()


async def _show_bets_main(event, is_msg: bool = False) -> None:
    tg_id = event.from_user.id
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == tg_id))
        user = r.scalar_one_or_none()
        active_r = await session.execute(
            select(Bet).where(Bet.user_id == user.id, Bet.status == BetStatus.active)
        ) if user else None
        active = list(active_r.scalars()) if active_r else []

    active_line = ""
    if active:
        active_line = f"\n\n🔥 <b>Активных ставок: {len(active)}</b>"

    text = (
        "🪦 <b>Режим «Ставки»</b>\n\n"
        "Поставь реальные Stars на выполнение привычки.\n\n"
        "• ✅ Выполнил все дни → Stars возвращаются + бонус XP\n"
        "• ❌ Пропустил → Stars уходят на благотворительность\n\n"
        "<i>Потеря мотивирует в 2.5× сильнее чем награда — доказано наукой.</i>"
        f"{active_line}"
    )
    kb = kb_bets_main(has_active=bool(active))
    if is_msg:
        await event.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        await event.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


# ─── Как это работает ────────────────────────────────────────────────────────

@router.callback_query(F.data == "bet:howto")
async def bet_howto(callback: CallbackQuery) -> None:
    b = InlineKeyboardBuilder()
    b.button(text="🪦 Попробовать", callback_data="bet:new")
    b.button(text="◀️ Назад",       callback_data="bet:main")
    b.adjust(2)
    await callback.message.edit_text(
        "🪦 <b>Как работают ставки</b>\n\n"
        "<b>1. Выбираешь привычку</b>\n"
        "   Например: «Утренняя пробежка»\n\n"
        "<b>2. Выбираешь срок и сумму</b>\n"
        "   Например: 7 дней, 100 Stars\n\n"
        "<b>3. Выбираешь благотворительность</b>\n"
        "   Врачи без границ, UNICEF, и др.\n\n"
        "<b>4. Stars замораживаются</b>\n"
        "   Они списываются сразу — честная игра\n\n"
        "<b>5. Выполняешь привычку каждый день</b>\n"
        "   Бот следит за прогрессом автоматически\n\n"
        "<b>Итог:</b>\n"
        "✅ Все дни выполнены → Stars возвращаются + <b>×2 XP</b>\n"
        "❌ Пропустил → Stars отправляются на твою благотворительность\n\n"
        "<i>Ты сам выбираешь кому помочь — это делает проигрыш менее болезненным.</i>",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Новая ставка — шаги ─────────────────────────────────────────────────────

@router.callback_query(F.data == "bet:new")
async def bet_new(callback: CallbackQuery, state: FSMContext) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        habits_r = await session.execute(
            select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        )
        habits = list(habits_r.scalars())

    if not habits:
        await callback.answer("Сначала добавь хотя бы одну привычку!", show_alert=True)
        return

    b = InlineKeyboardBuilder()
    for h in habits[:8]:
        streak = f" 🔥{h.streak_current}" if h.streak_current else ""
        b.button(text=f"{h.action[:28]}{streak}", callback_data=f"bet_habit:{h.id}")
    b.button(text="❌ Отмена", callback_data="bet:main")
    b.adjust(1)

    await callback.message.edit_text(
        "🪦 <b>Новая ставка</b>\n\n<b>Шаг 1/4</b> — Выбери привычку на которую ставишь:",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(BetStates.choosing_habit)
    await callback.answer()


@router.callback_query(BetStates.choosing_habit, F.data.startswith("bet_habit:"))
async def bet_choose_days(callback: CallbackQuery, state: FSMContext) -> None:
    habit_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        h = await session.get(Habit, habit_id)
    if not h:
        await state.clear()
        await callback.answer("Привычка не найдена", show_alert=True); return

    await state.update_data(habit_id=habit_id, habit_name=h.action)
    await callback.message.edit_text(
        f"🪦 <b>Ставка на «{h.action}»</b>\n\n"
        f"<b>Шаг 2/4</b> — Сколько дней подряд ты обязуешься выполнять?",
        reply_markup=kb_choose_days(),
        parse_mode="HTML"
    )
    await state.set_state(BetStates.choosing_days)
    await callback.answer()


@router.callback_query(BetStates.choosing_days, F.data.startswith("bet_days:"))
async def bet_choose_stars(callback: CallbackQuery, state: FSMContext) -> None:
    days = cb_int(callback.data, 1, default=7)
    await state.update_data(days=days)
    data = await state.get_data()

    await callback.message.edit_text(
        f"🪦 <b>«{data['habit_name']}» · {days} дней</b>\n\n"
        f"<b>Шаг 3/4</b> — Сколько Stars ставишь?\n\n"
        f"<i>Если проиграешь — эти Stars уйдут на благотворительность.</i>",
        reply_markup=kb_choose_stars(),
        parse_mode="HTML"
    )
    await state.set_state(BetStates.choosing_stars)
    await callback.answer()


@router.callback_query(BetStates.choosing_stars, F.data.startswith("bet_stars:"))
async def bet_choose_charity(callback: CallbackQuery, state: FSMContext) -> None:
    stars = cb_int(callback.data, 1, default=100)
    await state.update_data(stars=stars)
    data = await state.get_data()

    await callback.message.edit_text(
        f"🪦 <b>«{data['habit_name']}» · {data['days']} дней · {stars} ⭐️</b>\n\n"
        f"<b>Шаг 4/4</b> — Кому отправить Stars если проиграешь?\n\n"
        f"<i>Ты сам выбираешь — это делает проигрыш осмысленным.</i>",
        reply_markup=kb_choose_charity(),
        parse_mode="HTML"
    )
    await state.set_state(BetStates.choosing_charity)
    await callback.answer()


@router.callback_query(BetStates.choosing_charity, F.data.startswith("bet_charity:"))
async def bet_confirm(callback: CallbackQuery, state: FSMContext) -> None:
    charity_key = callback.data.split(":")[1]
    charity_name, charity_url = CHARITIES.get(charity_key, ("❓", "#"))
    await state.update_data(charity_key=charity_key, charity_name=charity_name, charity_url=charity_url)
    data = await state.get_data()

    today    = date_type.today()
    deadline = today + timedelta(days=data['days'])

    await callback.message.edit_text(
        f"🪦 <b>Подтверди ставку</b>\n\n"
        f"📌 Привычка: <b>{data['habit_name']}</b>\n"
        f"📅 Срок: <b>{data['days']} дней</b> (до {deadline.strftime('%d.%m.%Y')})\n"
        f"⭐️ Ставка: <b>{data['stars']} Stars</b>\n"
        f"❤️ Благотворительность: <b>{charity_name}</b>\n\n"
        f"<b>Stars спишутся сразу.</b>\n"
        f"✅ Выполнишь все дни → вернём Stars + ×2 XP\n"
        f"❌ Пропустишь → Stars уйдут в {charity_name}\n\n"
        f"<i>Готов рискнуть?</i>",
        reply_markup=kb_confirm_bet(data['habit_name'], data['days'], data['stars'], charity_name),
        parse_mode="HTML"
    )
    await state.set_state(BetStates.confirming)
    await callback.answer()


@router.callback_query(BetStates.confirming, F.data == "bet:confirm")
async def bet_pay(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()

    # Отправляем Stars invoice
    await callback.bot.send_invoice(
        chat_id=callback.from_user.id,
        title=f"🪦 Ставка: {data['habit_name'][:30]}",
        description=f"{data['days']} дней · {CHARITIES[data['charity_key']][0]}",
        payload=f"bet:{data['habit_id']}:{data['days']}:{data['charity_key']}",
        currency="XTR",
        prices=[LabeledPrice(label="Ставка OneStep", amount=data['stars'])],
    )
    await callback.message.edit_text(
        "⭐️ Оплати ставку в сообщении выше — и игра начнётся!",
        reply_markup=None
    )
    await callback.answer()


@router.pre_checkout_query(lambda q: q.invoice_payload.startswith("bet:"))
async def bet_pre_checkout(query: PreCheckoutQuery) -> None:
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def bet_paid(message: Message) -> None:
    payload = message.successful_payment.invoice_payload
    if not payload.startswith("bet:"):
        return  # передаём payment.py
    parts      = payload.split(":")
    habit_id   = int(parts[1])
    days       = int(parts[2])
    charity_key = parts[3]
    stars      = message.successful_payment.total_amount
    charity_name, charity_url = CHARITIES.get(charity_key, ("❓", "#"))

    today    = date_type.today()
    deadline = today + timedelta(days=days)

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            return
        h = await session.get(Habit, habit_id)
        if not h:
            await message.answer("⚠️ Привычка не найдена, но ставка принята.")
        bet = Bet(
            user_id=user.id, habit_id=habit_id,
            amount_stars=stars, days_target=days,
            charity=charity_name, status=BetStatus.active,
            started_at=today, deadline=deadline,
            tx_id=message.successful_payment.telegram_payment_charge_id,
        )
        session.add(bet)
        await session.commit()

    b = InlineKeyboardBuilder()
    b.button(text="📊 Мои ставки", callback_data="bet:list")
    b.button(text="◀️ Меню",       callback_data="back:main")
    b.adjust(2)

    await message.answer(
        f"🔥 <b>Ставка принята!</b>\n\n"
        f"Привычка: <b>{h.action if h else '—'}</b>\n"
        f"Срок: <b>{days} дней</b> (до {deadline.strftime('%d.%m.%Y')})\n"
        f"Ставка: <b>{stars} ⭐️</b>\n\n"
        f"Выполняй привычку каждый день — бот следит автоматически.\n"
        f"Удачи! Или нет. 😈",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )


# ─── Список ставок ────────────────────────────────────────────────────────────

@router.callback_query(F.data == "bet:list")
async def bet_list(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        bets_r = await session.execute(
            select(Bet).where(Bet.user_id == user.id)
            .order_by(Bet.created_at.desc()).limit(10)
        )
        bets = list(bets_r.scalars())

    if not bets:
        await callback.answer("Ставок пока нет", show_alert=True); return

    b = InlineKeyboardBuilder()
    STATUS_ICON = {BetStatus.active: "🔥", BetStatus.won: "✅", BetStatus.lost: "💀", BetStatus.cancelled: "🚫"}
    for bet in bets:
        icon = STATUS_ICON.get(bet.status, "❓")
        b.button(
            text=f"{icon} {bet.days_done}/{bet.days_target}д · {bet.amount_stars}⭐️",
            callback_data=f"bet_view:{bet.id}"
        )
    b.button(text="🪦 Новая ставка", callback_data="bet:new")
    b.button(text="◀️ Назад",        callback_data="bet:main")
    b.adjust(1)

    await callback.message.edit_text(
        "📊 <b>Мои ставки</b>",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bet_view:"))
async def bet_view(callback: CallbackQuery) -> None:
    bet_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        bet = await session.get(Bet, bet_id)
        h   = await session.get(Habit, bet.habit_id) if bet else None

    if not bet:
        await callback.answer("Не найдено"); return

    STATUS_TEXT = {
        BetStatus.active:    "🔥 Идёт",
        BetStatus.won:       "✅ Победа!",
        BetStatus.lost:      "💀 Проиграна",
        BetStatus.cancelled: "🚫 Отменена",
    }
    bar_done  = "█" * bet.days_done
    bar_left  = "░" * max(0, bet.days_target - bet.days_done)
    progress  = f"<code>{bar_done}{bar_left}</code>  {bet.days_done}/{bet.days_target}"

    await callback.message.edit_text(
        f"🪦 <b>Ставка</b>\n\n"
        f"Привычка: <b>{h.action if h else '—'}</b>\n"
        f"Статус: {STATUS_TEXT.get(bet.status, '❓')}\n"
        f"Прогресс: {progress}\n"
        f"Ставка: <b>{bet.amount_stars} ⭐️</b>\n"
        f"Благотворительность: {bet.charity}\n"
        f"Дедлайн: {bet.deadline.strftime('%d.%m.%Y')}",
        reply_markup=kb_bet_item(bet_id, bet.status),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("bet_cancel:"))
async def bet_cancel(callback: CallbackQuery) -> None:
    bet_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        bet = await session.get(Bet, bet_id)
        if bet and bet.status == BetStatus.active:
            bet.status = BetStatus.cancelled
            await session.commit()
    await callback.answer("Ставка отменена. Stars не возвращаются.", show_alert=True)
    await bet_list(callback)