"""
buddy.py — Buddy System: партнёрство и совместные вызовы

Сценарии:
1. Найти партнёра по @username → отправить запрос
2. Принять / отклонить входящий запрос
3. Просмотр сравнительной статистики с партнёром
4. Создать совместный вызов (название, кол-во дней)
5. Отметить выполнение вызова за сегодня
6. Просмотр прогресса вызовов
7. Завершить партнёрство
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import BuddyStatus, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.services import buddy_service as bs

router = Router()


class BuddyStates(StatesGroup):
    entering_username    = State()
    entering_ch_title    = State()
    entering_ch_days     = State()
    entering_done_note   = State()


# ─── Клавиатуры ───────────────────────────────────────────────────────────────

def kb_buddy_main(has_pair: bool, pending_count: int = 0):
    b = InlineKeyboardBuilder()
    if pending_count > 0:
        b.button(text=f"🔔 Запросы ({pending_count})", callback_data="buddy:requests")
    if has_pair:
        b.button(text="👥 Мой партнёр",         callback_data="buddy:partner")
        b.button(text="📊 Сравнение",            callback_data="buddy:compare")
        b.button(text="🏆 Вызовы",               callback_data="buddy:challenges")
        b.button(text="➕ Новый вызов",           callback_data="buddy:new_challenge")
        b.button(text="🚪 Завершить партнёрство", callback_data="buddy:end_confirm")
    else:
        b.button(text="👋 Найти партнёра",        callback_data="buddy:find")
    b.button(text="◀️ Назад", callback_data="back:main")
    b.adjust(1)
    return b.as_markup()


def kb_request_answer(pair_id: int):
    b = InlineKeyboardBuilder()
    b.button(text="✅ Принять",  callback_data=f"buddy:accept:{pair_id}")
    b.button(text="❌ Отклонить", callback_data=f"buddy:decline:{pair_id}")
    b.adjust(2)
    return b.as_markup()


def kb_challenge_list(challenges, user_id: int):
    b = InlineKeyboardBuilder()
    for ch in challenges:
        b.button(
            text=f"🏆 {ch.title[:30]}",
            callback_data=f"buddy:ch_view:{ch.id}"
        )
    b.button(text="➕ Создать вызов", callback_data="buddy:new_challenge")
    b.button(text="◀️ Назад",        callback_data="buddy:menu")
    b.adjust(1)
    return b.as_markup()


def kb_challenge_actions(ch_id: int, done_today: bool):
    b = InlineKeyboardBuilder()
    if not done_today:
        b.button(text="✅ Выполнено сегодня!", callback_data=f"buddy:ch_done:{ch_id}")
    else:
        b.button(text="✅ Сегодня отмечено",   callback_data="buddy:noop")
    b.button(text="◀️ Назад", callback_data="buddy:challenges")
    b.adjust(1)
    return b.as_markup()


def kb_end_confirm():
    b = InlineKeyboardBuilder()
    b.button(text="⚠️ Да, завершить", callback_data="buddy:end_yes")
    b.button(text="◀️ Отмена",        callback_data="buddy:menu")
    b.adjust(2)
    return b.as_markup()


# ─── Вспомогательные ─────────────────────────────────────────────────────────

async def _get_user(session, tg_id: int) -> User | None:
    r = await session.execute(select(User).where(User.telegram_id == tg_id))
    return r.scalar_one_or_none()


def _progress_bar(done: int, total: int, width: int = 10) -> str:
    if total == 0:
        return "░" * width
    filled = min(round(done / total * width), width)
    return "█" * filled + "░" * (width - filled)


# ─── Главный экран Buddy ─────────────────────────────────────────────────────

@router.message(Command("buddy"))
async def cmd_buddy(message: Message) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, message.from_user.id)
        if not user:
            await message.answer("Сначала /start"); return
        pair    = await bs.get_active_pair(session, user.id)
        pending = await bs.get_pending_requests(session, user.id)
    await message.answer(
        await _buddy_menu_text(pair, pending),
        reply_markup=kb_buddy_main(pair is not None, len(pending)),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "menu:buddy")
async def menu_buddy(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        if not user:
            await callback.answer(); return
        pair    = await bs.get_active_pair(session, user.id)
        pending = await bs.get_pending_requests(session, user.id)
    await callback.message.edit_text(
        await _buddy_menu_text(pair, pending),
        reply_markup=kb_buddy_main(pair is not None, len(pending)),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "buddy:menu")
async def back_to_menu(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        pair    = await bs.get_active_pair(session, user.id)
        pending = await bs.get_pending_requests(session, user.id)
    await callback.message.edit_text(
        await _buddy_menu_text(pair, pending),
        reply_markup=kb_buddy_main(pair is not None, len(pending)),
        parse_mode="HTML"
    )
    await callback.answer()


async def _buddy_menu_text(pair, pending) -> str:
    if pair:
        return (
            "👥 <b>Buddy System</b>\n\n"
            "У тебя есть активный партнёр! 🤝\n"
            "Держите друг друга ответственными каждый день."
        )
    lines = ["👥 <b>Buddy System</b>\n\n"]
    if pending:
        lines.append(f"🔔 <b>Входящих запросов: {len(pending)}</b>\n\n")
    lines.append(
        "Найди партнёра и держите друг друга в тонусе.\n\n"
        "Как это работает:\n"
        "• Отправь запрос другу по @username\n"
        "• Создавайте совместные вызовы\n"
        "• Отмечайте выполнение каждый день\n"
        "• Смотрите сравнительную статистику"
    )
    return "".join(lines)


# ─── Найти партнёра ───────────────────────────────────────────────────────────

@router.callback_query(F.data == "buddy:find")
async def buddy_find(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text(
        "👋 <b>Найти партнёра</b>\n\n"
        "Напиши @username или Telegram ID партнёра:\n"
        "<i>Например: @ivan_ivanov или 123456789</i>",
        parse_mode="HTML"
    )
    await state.set_state(BuddyStates.entering_username)
    await callback.answer()


@router.message(BuddyStates.entering_username)
async def buddy_find_input(message: Message, state: FSMContext) -> None:
    text = message.text.strip()
    async with async_session_factory() as session:
        me = await _get_user(session, message.from_user.id)
        if not me:
            await state.clear(); return

        # Ищем по username или telegram_id
        partner = None
        if text.startswith("@") or not text.isdigit():
            partner = await bs.find_user_by_username(session, text)
        elif text.isdigit():
            partner = await bs.find_user_by_id(session, int(text))

        if not partner:
            await message.answer(
                "❌ Пользователь не найден.\n\n"
                "Убедись что:\n"
                "• Пользователь уже зарегистрирован в боте\n"
                "• Username написан правильно (с @ или без)\n\n"
                "Попробуй ещё раз или /cancel для отмены:",
                parse_mode="HTML"
            )
            return

        if partner.id == me.id:
            await message.answer("😅 Нельзя добавить себя в партнёры. Введи другой username:")
            return

        # Отправляем запрос
        ok, result = await bs.send_buddy_request(session, me, partner)

        if not ok:
            await message.answer(f"❌ {result}", reply_markup=kb_main_menu())
            await state.clear()
            return

        # Уведомляем партнёра
        pair_id = int(result)
        try:
            await message.bot.send_message(
                partner.telegram_id,
                f"🤝 <b>Запрос на партнёрство!</b>\n\n"
                f"<b>{me.name or me.username}</b> хочет стать твоим Buddy.\n\n"
                f"Вместе вы будете держать друг друга ответственными за привычки и вызовы!",
                reply_markup=kb_request_answer(pair_id),
                parse_mode="HTML"
            )
        except Exception:
            pass  # Пользователь мог заблокировать бота

    partner_name = partner.name or f"@{partner.username}" or "пользователь"
    await message.answer(
        f"✅ <b>Запрос отправлен!</b>\n\n"
        f"Ждём пока {partner_name} примет приглашение. 🤞",
        reply_markup=kb_main_menu(),
        parse_mode="HTML"
    )
    await state.clear()


# ─── Принять / отклонить запрос ───────────────────────────────────────────────

@router.callback_query(F.data == "buddy:requests")
async def buddy_requests(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user    = await _get_user(session, callback.from_user.id)
        pending = await bs.get_pending_requests(session, user.id)

        if not pending:
            await callback.answer("Входящих запросов нет", show_alert=True)
            return

        lines = ["🔔 <b>Входящие запросы</b>\n"]
        for pair in pending:
            req_r = await session.execute(select(User).where(User.id == pair.requester_id))
            req   = req_r.scalar_one_or_none()
            name  = req.name or f"@{req.username}" if req else "Неизвестный"
            lines.append(f"\n👤 <b>{name}</b>")
            if req and req.discipline_score:
                lines.append(f"\n💎 Discipline: {req.discipline_score}/100")

    b = InlineKeyboardBuilder()
    for pair in pending:
        b.button(text=f"✅ Принять",   callback_data=f"buddy:accept:{pair.id}")
        b.button(text=f"❌ Отклонить", callback_data=f"buddy:decline:{pair.id}")
    b.button(text="◀️ Назад", callback_data="buddy:menu")
    b.adjust(2, 1)

    await callback.message.edit_text("\n".join(lines), reply_markup=b.as_markup(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("buddy:accept:"))
async def buddy_accept(callback: CallbackQuery) -> None:
    pair_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        ok   = await bs.accept_request(session, pair_id, user.id)
        if not ok:
            await callback.answer("Запрос не найден", show_alert=True); return

        # Находим инициатора чтобы уведомить
        from app.database.models import BuddyPair
        pair_r = await session.execute(select(BuddyPair).where(BuddyPair.id == pair_id))
        pair   = pair_r.scalar_one_or_none()
        req_r  = await session.execute(select(User).where(User.id == pair.requester_id))
        requester = req_r.scalar_one_or_none()

    # Уведомляем инициатора
    if requester:
        try:
            await callback.bot.send_message(
                requester.telegram_id,
                f"🎉 <b>{user.name or user.username} принял(а) твой запрос!</b>\n\n"
                f"Вы теперь Buddy-партнёры. Создайте первый совместный вызов! 🏆\n\n"
                f"/buddy — открыть Buddy System",
                parse_mode="HTML"
            )
        except Exception:
            pass

    await callback.message.edit_text(
        f"🤝 <b>Партнёрство установлено!</b>\n\n"
        f"Теперь вы с {requester.name or 'партнёром'} — Buddy!\n"
        f"Создайте первый совместный вызов 👇",
        reply_markup=kb_buddy_main(has_pair=True),
        parse_mode="HTML"
    )
    await callback.answer("✅ Партнёр принят!")


@router.callback_query(F.data.startswith("buddy:decline:"))
async def buddy_decline(callback: CallbackQuery) -> None:
    pair_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        await bs.decline_request(session, pair_id, user.id)
    await callback.message.edit_text(
        "❌ Запрос отклонён.",
        reply_markup=kb_buddy_main(has_pair=False),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Карточка партнёра ────────────────────────────────────────────────────────

@router.callback_query(F.data == "buddy:partner")
async def buddy_partner_card(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user    = await _get_user(session, callback.from_user.id)
        partner = await bs.get_partner(session, user.id)
        pair    = await bs.get_active_pair(session, user.id)

    if not partner or not pair:
        await callback.answer("Партнёр не найден", show_alert=True); return

    from datetime import date as _d
    days_together = (_d.today() - pair.accepted_at.date()).days if pair.accepted_at else 0

    disc = partner.discipline_score or 50
    bar  = "█" * round(disc / 10) + "░" * (10 - round(disc / 10))

    text = (
        f"👤 <b>{partner.name or partner.username or 'Партнёр'}</b>\n\n"
        f"💎 Discipline: <code>{bar}</code> {disc}/100\n"
        f"🤝 Вместе: {days_together} дней\n"
        f"🎯 Цель: {partner.purpose or '—'}\n"
    )

    b = InlineKeyboardBuilder()
    b.button(text="📊 Сравнение",  callback_data="buddy:compare")
    b.button(text="🏆 Вызовы",    callback_data="buddy:challenges")
    b.button(text="◀️ Назад",     callback_data="buddy:menu")
    b.adjust(2, 1)

    await callback.message.edit_text(text, reply_markup=b.as_markup(), parse_mode="HTML")
    await callback.answer()


# ─── Сравнительная статистика ─────────────────────────────────────────────────

@router.callback_query(F.data == "buddy:compare")
async def buddy_compare(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user    = await _get_user(session, callback.from_user.id)
        partner = await bs.get_partner(session, user.id)
        if not partner:
            await callback.answer("Партнёр не найден", show_alert=True); return

        stats = await bs.get_buddy_stats(session, user.id, partner.id)

    me_s  = stats["me"]
    p_s   = stats["partner"]
    me_name = user.name or "Ты"
    p_name  = partner.name or "Партнёр"

    def _bar(pct): return "█" * round(pct / 10) + "░" * (10 - round(pct / 10))
    def _win(a, b): return "🏆" if a > b else ("🤝" if a == b else "")

    me_streak_days, me_streak_habit   = stats["me_streak"]
    p_streak_days,  p_streak_habit    = stats["partner_streak"]

    text = (
        f"📊 <b>Сравнение за 7 дней</b>\n\n"
        f"<b>🔥 Привычки (% выполнения)</b>\n"
        f"{me_name}: <code>{_bar(me_s['habits_pct'])}</code> {me_s['habits_pct']}% {_win(me_s['habits_pct'], p_s['habits_pct'])}\n"
        f"{p_name}:  <code>{_bar(p_s['habits_pct'])}</code> {p_s['habits_pct']}% {_win(p_s['habits_pct'], me_s['habits_pct'])}\n\n"
        f"<b>✅ Задачи выполнено</b>\n"
        f"{me_name}: {me_s['tasks']} {_win(me_s['tasks'], p_s['tasks'])}\n"
        f"{p_name}:  {p_s['tasks']} {_win(p_s['tasks'], me_s['tasks'])}\n\n"
        f"<b>⏱ Фокус (минут)</b>\n"
        f"{me_name}: {me_s['focus']} мин {_win(me_s['focus'], p_s['focus'])}\n"
        f"{p_name}:  {p_s['focus']} мин {_win(p_s['focus'], me_s['focus'])}\n\n"
        f"<b>🔥 Лучший стрик</b>\n"
        f"{me_name}: {me_streak_days} дн — {me_streak_habit}\n"
        f"{p_name}:  {p_streak_days} дн — {p_streak_habit}"
    )

    b = InlineKeyboardBuilder()
    b.button(text="🏆 Вызовы", callback_data="buddy:challenges")
    b.button(text="◀️ Назад",  callback_data="buddy:menu")
    b.adjust(2)

    await callback.message.edit_text(text, reply_markup=b.as_markup(), parse_mode="HTML")
    await callback.answer()


# ─── Вызовы ───────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "buddy:challenges")
async def buddy_challenges(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        pair = await bs.get_active_pair(session, user.id)
        if not pair:
            await callback.answer("Сначала найди партнёра", show_alert=True); return
        challenges = await bs.get_active_challenges(session, pair.id)

    if not challenges:
        b = InlineKeyboardBuilder()
        b.button(text="➕ Создать первый вызов", callback_data="buddy:new_challenge")
        b.button(text="◀️ Назад",               callback_data="buddy:menu")
        b.adjust(1)
        await callback.message.edit_text(
            "🏆 <b>Совместные вызовы</b>\n\n"
            "Вызовов пока нет. Создай первый — и держите друг друга ответственными! 💪",
            reply_markup=b.as_markup(), parse_mode="HTML"
        )
    else:
        await callback.message.edit_text(
            f"🏆 <b>Совместные вызовы</b>\n\nАктивных: {len(challenges)}",
            reply_markup=kb_challenge_list(challenges, user.id),
            parse_mode="HTML"
        )
    await callback.answer()


@router.callback_query(F.data.startswith("buddy:ch_view:"))
async def buddy_ch_view(callback: CallbackQuery) -> None:
    ch_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        from app.database.models import BuddyChallenge, BuddyPair
        user = await _get_user(session, callback.from_user.id)
        ch_r = await session.execute(select(BuddyChallenge).where(BuddyChallenge.id == ch_id))
        ch   = ch_r.scalar_one_or_none()
        if not ch:
            await callback.answer("Вызов не найден", show_alert=True); return

        pair_r = await session.execute(select(BuddyPair).where(BuddyPair.id == ch.pair_id))
        pair   = pair_r.scalar_one_or_none()

        progress = await bs.get_challenge_progress(session, ch, pair)

        req_r = await session.execute(select(User).where(User.id == pair.requester_id))
        req   = req_r.scalar_one_or_none()
        part_r = await session.execute(select(User).where(User.id == pair.partner_id))
        part   = part_r.scalar_one_or_none()

    my_user_id = user.id
    done_today = (
        progress["req_today"]  if my_user_id == pair.requester_id
        else progress["part_today"]
    )

    req_name  = req.name  or "Участник 1"
    part_name = part.name or "Участник 2"
    days_left = (ch.end_date - __import__('datetime').date.today()).days

    def _pbar(done, total):
        return _progress_bar(done, total) + f" {done}/{total}"

    text = (
        f"🏆 <b>{ch.title}</b>\n"
        + (f"<i>{ch.description}</i>\n" if ch.description else "")
        + f"\n📅 {ch.start_date.strftime('%d.%m')} → {ch.end_date.strftime('%d.%m')}  "
        + f"{'⏰ Осталось ' + str(days_left) + ' дн.' if days_left >= 0 else '⌛️ Завершён'}\n\n"
        f"<b>Прогресс:</b>\n"
        f"{req_name}:  <code>{_pbar(progress['req_done'], progress['total_days'])}</code>"
        + (" ✅" if progress["req_today"] else "") + "\n"
        f"{part_name}: <code>{_pbar(progress['part_done'], progress['total_days'])}</code>"
        + (" ✅" if progress["part_today"] else "")
    )

    await callback.message.edit_text(
        text,
        reply_markup=kb_challenge_actions(ch_id, done_today),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "buddy:new_challenge")
async def buddy_new_challenge(callback: CallbackQuery, state: FSMContext) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        pair = await bs.get_active_pair(session, user.id)
        if not pair:
            await callback.answer("Сначала найди партнёра", show_alert=True); return
    await callback.message.edit_text(
        "🏆 <b>Новый совместный вызов</b>\n\n"
        "Напиши название вызова:\n"
        "<i>• Медитация каждый день\n"
        "• Пить 2л воды\n"
        "• Зарядка по утрам\n"
        "• Не есть сахар</i>",
        parse_mode="HTML"
    )
    await state.set_state(BuddyStates.entering_ch_title)
    await callback.answer()


@router.message(BuddyStates.entering_ch_title)
async def buddy_ch_title(message: Message, state: FSMContext) -> None:
    await state.update_data(ch_title=message.text.strip())
    await message.answer(
        "📅 <b>На сколько дней вызов?</b>\n\n"
        "<i>7  /  14  /  21  /  30</i>\n\n"
        "Или напиши своё число (1–90):",
        parse_mode="HTML"
    )
    await state.set_state(BuddyStates.entering_ch_days)


@router.message(BuddyStates.entering_ch_days)
async def buddy_ch_days(message: Message, state: FSMContext) -> None:
    text = message.text.strip()
    if not text.isdigit() or not (1 <= int(text) <= 90):
        await message.answer("❌ Введи число от 1 до 90:")
        return

    days = int(text)
    data = await state.get_data()
    title = data.get("ch_title", "Вызов")

    async with async_session_factory() as session:
        user    = await _get_user(session, message.from_user.id)
        pair    = await bs.get_active_pair(session, user.id)
        partner = await bs.get_partner(session, user.id)
        if not pair or not partner:
            await message.answer("Партнёр не найден"); await state.clear(); return

        ch = await bs.create_challenge(session, pair, user, title, days)

    # Уведомляем партнёра
    try:
        await message.bot.send_message(
            partner.telegram_id,
            f"🏆 <b>{user.name or 'Партнёр'} создал(а) вызов!</b>\n\n"
            f"<b>{ch.title}</b> — {ch.days} дней\n"
            f"📅 {ch.start_date.strftime('%d.%m')} → {ch.end_date.strftime('%d.%m')}\n\n"
            f"Отмечай выполнение каждый день! /buddy",
            parse_mode="HTML"
        )
    except Exception:
        pass

    await message.answer(
        f"✅ <b>Вызов создан!</b>\n\n"
        f"🏆 <b>{ch.title}</b> — {ch.days} дней\n"
        f"📅 {ch.start_date.strftime('%d.%m')} → {ch.end_date.strftime('%d.%m')}\n\n"
        f"Партнёр уведомлён. Отмечайте выполнение каждый день! 💪",
        reply_markup=kb_main_menu(),
        parse_mode="HTML"
    )
    await state.clear()


@router.callback_query(F.data.startswith("buddy:ch_done:"))
async def buddy_ch_done(callback: CallbackQuery) -> None:
    ch_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        user    = await _get_user(session, callback.from_user.id)
        ok, msg = await bs.mark_challenge_done(session, ch_id, user.id)
        if not ok:
            await callback.answer("Уже отмечено сегодня ✅", show_alert=True); return

        # Находим партнёра и уведомляем
        from app.database.models import BuddyChallenge, BuddyPair
        ch_r = await session.execute(select(BuddyChallenge).where(BuddyChallenge.id == ch_id))
        ch   = ch_r.scalar_one_or_none()
        pair_r = await session.execute(select(BuddyPair).where(BuddyPair.id == ch.pair_id))
        pair   = pair_r.scalar_one_or_none()

        partner_id = pair.partner_id if pair.requester_id == user.id else pair.requester_id
        part_r     = await session.execute(select(User).where(User.id == partner_id))
        partner    = part_r.scalar_one_or_none()

        progress = await bs.get_challenge_progress(session, ch, pair)

    # Уведомляем партнёра о выполнении
    if partner:
        try:
            my_done = progress["req_done"] if user.id == pair.requester_id else progress["part_done"]
            await callback.bot.send_message(
                partner.telegram_id,
                f"💪 <b>{user.name or 'Партнёр'} выполнил(а) вызов!</b>\n\n"
                f"🏆 {ch.title}\n"
                f"День {my_done}/{ch.days}\n\n"
                f"Твоя очередь! /buddy",
                parse_mode="HTML"
            )
        except Exception:
            pass

    # Обновляем карточку вызова
    await callback.answer("✅ Отлично! Партнёр уведомлён", show_alert=True)
    # Показываем обновлённую карточку
    await buddy_ch_view(callback)


@router.callback_query(F.data == "buddy:noop")
async def buddy_noop(callback: CallbackQuery) -> None:
    await callback.answer("Уже отмечено сегодня ✅")


# ─── Завершить партнёрство ────────────────────────────────────────────────────

@router.callback_query(F.data == "buddy:end_confirm")
async def buddy_end_confirm(callback: CallbackQuery) -> None:
    await callback.message.edit_text(
        "⚠️ <b>Завершить партнёрство?</b>\n\n"
        "Все активные вызовы будут закрыты.\n"
        "Статистика сохранится.",
        reply_markup=kb_end_confirm(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "buddy:end_yes")
async def buddy_end_yes(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user    = await _get_user(session, callback.from_user.id)
        partner = await bs.get_partner(session, user.id)
        ok      = await bs.end_partnership(session, user.id)

    if partner:
        try:
            await callback.bot.send_message(
                partner.telegram_id,
                f"😔 <b>{user.name or 'Партнёр'} завершил(а) партнёрство.</b>\n\n"
                f"Спасибо за совместную работу! Найти нового партнёра: /buddy",
                parse_mode="HTML"
            )
        except Exception:
            pass

    await callback.message.edit_text(
        "✅ <b>Партнёрство завершено.</b>\n\n"
        "Ты снова свободен. Найди нового партнёра когда будешь готов! 💪",
        reply_markup=kb_buddy_main(has_pair=False),
        parse_mode="HTML"
    )
    await callback.answer()