"""
admin.py — Админ-панель
Доступ только для ADMIN_IDS из config.py
Функции: пользователи, premium, рассылка, статистика, бан, логи
"""
import logging
from datetime import date as date_type, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import func, select

from app.database.models import DailyStats, Habit, Referral, Task, User
from app.database.session import async_session_factory

router = Router()
logger = logging.getLogger(__name__)


# ─── FSM ──────────────────────────────────────────────────────────────────────

class AdminStates(StatesGroup):
    searching_user    = State()
    broadcasting      = State()
    confirm_broadcast = State()


# ─── Фильтр доступа ───────────────────────────────────────────────────────────

async def is_admin(telegram_id: int) -> bool:
    from app.config import settings
    return telegram_id in settings.ADMIN_IDS


# ─── Клавиатуры ───────────────────────────────────────────────────────────────

def kb_admin_main():
    builder = InlineKeyboardBuilder()
    builder.button(text="👥 Пользователи",    callback_data="adm:users:0")
    builder.button(text="📊 Статистика",      callback_data="adm:stats")
    builder.button(text="📣 Рассылка",        callback_data="adm:broadcast")
    builder.button(text="🔍 Найти юзера",     callback_data="adm:search")
    builder.button(text="📋 Логи ошибок",     callback_data="adm:logs")
    builder.adjust(2, 2, 1)
    return builder.as_markup()


def kb_user_actions(user_id: int, is_premium: bool, is_banned: bool):
    builder = InlineKeyboardBuilder()
    if is_premium:
        builder.button(text="⬇️ Снять Premium", callback_data=f"adm:unpremium:{user_id}")
    else:
        builder.button(text="⭐️ Выдать Premium", callback_data=f"adm:premium:{user_id}")
    if is_banned:
        builder.button(text="✅ Разбанить",  callback_data=f"adm:unban:{user_id}")
    else:
        builder.button(text="🚫 Забанить",   callback_data=f"adm:ban:{user_id}")
    builder.button(text="◀️ Назад",         callback_data="adm:users:0")
    builder.adjust(2, 1)
    return builder.as_markup()


def kb_users_page(page: int, total: int, per_page: int = 10):
    builder = InlineKeyboardBuilder()
    if page > 0:
        builder.button(text="◀️", callback_data=f"adm:users:{page - 1}")
    if (page + 1) * per_page < total:
        builder.button(text="▶️", callback_data=f"adm:users:{page + 1}")
    builder.button(text="🏠 Меню", callback_data="adm:main")
    builder.adjust(2, 1)
    return builder.as_markup()


def kb_confirm_broadcast():
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Отправить",  callback_data="adm:broadcast_confirm")
    builder.button(text="❌ Отменить",  callback_data="adm:main")
    builder.adjust(2)
    return builder.as_markup()


# ─── /admin ───────────────────────────────────────────────────────────────────

@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    if not await is_admin(message.from_user.id):
        return
    async with async_session_factory() as session:
        total = await session.scalar(select(func.count(User.id)))
        premium = await session.scalar(
            select(func.count(User.id)).where(User.subscription_status == "premium")
        )
    await message.answer(
        f"🔧 <b>Админ-панель OneStep</b>\n\n"
        f"👥 Всего пользователей: <b>{total}</b>\n"
        f"⭐️ Premium: <b>{premium}</b>",
        reply_markup=kb_admin_main(),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "adm:main")
async def adm_main(callback: CallbackQuery, state: FSMContext = None) -> None:
    if not await is_admin(callback.from_user.id):
        return
    if state:
        await state.clear()
    async with async_session_factory() as session:
        total = await session.scalar(select(func.count(User.id)))
        premium = await session.scalar(
            select(func.count(User.id)).where(User.subscription_status == "premium")
        )
    await callback.message.edit_text(
        f"🔧 <b>Админ-панель OneStep</b>\n\n"
        f"👥 Всего пользователей: <b>{total}</b>\n"
        f"⭐️ Premium: <b>{premium}</b>",
        reply_markup=kb_admin_main(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Список пользователей ─────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("adm:users:"))
async def adm_users(callback: CallbackQuery) -> None:
    if not await is_admin(callback.from_user.id):
        return
    page = int(callback.data.split(":")[2])
    per_page = 10
    offset = page * per_page

    async with async_session_factory() as session:
        total = await session.scalar(select(func.count(User.id)))
        result = await session.execute(
            select(User).order_by(User.created_at.desc()).offset(offset).limit(per_page)
        )
        users = list(result.scalars().all())

    lines = [f"👥 <b>Пользователи</b> (стр. {page + 1}, всего {total})\n"]
    for u in users:
        status = "⭐️" if u.subscription_status == "premium" else "👤"
        banned = " 🚫" if u.subscription_status == "banned" else ""
        name = u.name or u.username or f"id{u.telegram_id}"
        lines.append(f"{status} <code>{u.telegram_id}</code> — {name}{banned}")

    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=kb_users_page(page, total, per_page),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Поиск пользователя ───────────────────────────────────────────────────────

@router.callback_query(F.data == "adm:search")
async def adm_search_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await is_admin(callback.from_user.id):
        return
    await callback.message.edit_text(
        "🔍 Введи <b>Telegram ID</b> или <b>username</b> пользователя:",
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.searching_user)
    await callback.answer()


@router.message(AdminStates.searching_user)
async def adm_search_result(message: Message, state: FSMContext) -> None:
    if not await is_admin(message.from_user.id):
        return
    query = message.text.strip().lstrip("@")

    async with async_session_factory() as session:
        # Пробуем по telegram_id
        user = None
        if query.isdigit():
            result = await session.execute(
                select(User).where(User.telegram_id == int(query))
            )
            user = result.scalar_one_or_none()
        # Пробуем по username
        if not user:
            result = await session.execute(
                select(User).where(User.username == query)
            )
            user = result.scalar_one_or_none()

        if not user:
            await message.answer("❌ Пользователь не найден.", reply_markup=kb_admin_main())
            await state.clear()
            return

        habits_count = await session.scalar(
            select(func.count(Habit.id)).where(Habit.user_id == user.id, Habit.is_active == True)
        )
        tasks_count = await session.scalar(
            select(func.count(Task.id)).where(Task.user_id == user.id, Task.is_done == True)
        )

    await state.clear()
    is_premium = user.subscription_status == "premium"
    is_banned  = user.subscription_status == "banned"

    text = (
        f"👤 <b>Пользователь</b>\n\n"
        f"ID: <code>{user.telegram_id}</code>\n"
        f"Имя: {user.name or '—'}\n"
        f"Username: @{user.username or '—'}\n"
        f"Статус: {'⭐️ Premium' if is_premium else '🚫 Заблокирован' if is_banned else '👤 Free'}\n"
        f"Стиль: {user.style}\n"
        f"Discipline: {user.discipline_score}/100\n"
        f"Привычек: {habits_count}  |  Задач выполнено: {tasks_count}\n"
        f"Реф. код: {user.referral_code or '—'}\n"
        f"Регистрация: {user.created_at.strftime('%d.%m.%Y') if user.created_at else '—'}"
    )
    await message.answer(
        text,
        reply_markup=kb_user_actions(user.id, is_premium, is_banned),
        parse_mode="HTML"
    )


# ─── Premium / Ban ────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("adm:premium:"))
async def adm_give_premium(callback: CallbackQuery) -> None:
    if not await is_admin(callback.from_user.id):
        return
    user_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if user:
            user.subscription_status = "premium"
            await session.commit()
            try:
                await callback.bot.send_message(
                    user.telegram_id,
                    "🎉 Тебе выдан <b>Premium</b> доступ! Наслаждайся всеми функциями.",
                    parse_mode="HTML"
                )
            except Exception:
                pass
    await callback.answer("✅ Premium выдан")
    await adm_main(callback, None)


@router.callback_query(F.data.startswith("adm:unpremium:"))
async def adm_remove_premium(callback: CallbackQuery) -> None:
    if not await is_admin(callback.from_user.id):
        return
    user_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if user:
            user.subscription_status = "free"
            await session.commit()
    await callback.answer("Premium снят")
    await adm_main(callback, None)


@router.callback_query(F.data.startswith("adm:ban:"))
async def adm_ban(callback: CallbackQuery) -> None:
    if not await is_admin(callback.from_user.id):
        return
    user_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if user:
            user.subscription_status = "banned"
            await session.commit()
    await callback.answer("🚫 Пользователь заблокирован")
    await adm_main(callback, None)


@router.callback_query(F.data.startswith("adm:unban:"))
async def adm_unban(callback: CallbackQuery) -> None:
    if not await is_admin(callback.from_user.id):
        return
    user_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        result = await session.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if user:
            user.subscription_status = "free"
            await session.commit()
    await callback.answer("✅ Пользователь разблокирован")
    await adm_main(callback, None)


# ─── Статистика бота ──────────────────────────────────────────────────────────

@router.callback_query(F.data == "adm:stats")
async def adm_stats(callback: CallbackQuery) -> None:
    if not await is_admin(callback.from_user.id):
        return
    today = date_type.today()
    week_ago = today - timedelta(days=7)

    async with async_session_factory() as session:
        total_users  = await session.scalar(select(func.count(User.id)))
        premium_users = await session.scalar(
            select(func.count(User.id)).where(User.subscription_status == "premium")
        )
        banned_users = await session.scalar(
            select(func.count(User.id)).where(User.subscription_status == "banned")
        )
        total_habits = await session.scalar(
            select(func.count(Habit.id)).where(Habit.is_active == True)
        )
        total_tasks_done = await session.scalar(
            select(func.count(Task.id)).where(Task.is_done == True)
        )
        total_referrals = await session.scalar(select(func.count(Referral.id)))

        # DAU — уникальных юзеров с активностью за сегодня
        dau = await session.scalar(
            select(func.count(DailyStats.user_id)).where(DailyStats.date == today)
        )
        # WAU — за неделю
        wau_result = await session.execute(
            select(DailyStats.user_id)
            .where(DailyStats.date >= week_ago)
            .distinct()
        )
        wau = len(list(wau_result.scalars().all()))

        # Новых за сегодня
        new_today = await session.scalar(
            select(func.count(User.id)).where(
                func.date(User.created_at) == today
            )
        )
        # Новых за неделю
        new_week = await session.scalar(
            select(func.count(User.id)).where(
                func.date(User.created_at) >= week_ago
            )
        )

    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Назад", callback_data="adm:main")

    await callback.message.edit_text(
        f"📊 <b>Статистика бота</b>\n\n"
        f"👥 Всего юзеров: <b>{total_users}</b>\n"
        f"   ⭐️ Premium: {premium_users}  🚫 Забанено: {banned_users}\n"
        f"   🆕 Новых сегодня: {new_today}  за неделю: {new_week}\n\n"
        f"📈 Активность:\n"
        f"   DAU (сегодня): <b>{dau}</b>\n"
        f"   WAU (неделя): <b>{wau}</b>\n\n"
        f"🔥 Контент:\n"
        f"   Привычек активных: {total_habits}\n"
        f"   Задач выполнено: {total_tasks_done}\n"
        f"   Рефералов всего: {total_referrals}",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Рассылка ─────────────────────────────────────────────────────────────────

@router.callback_query(F.data == "adm:broadcast")
async def adm_broadcast_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await is_admin(callback.from_user.id):
        return
    await callback.message.edit_text(
        "📣 Напиши текст рассылки.\n\n"
        "<i>Поддерживается HTML: &lt;b&gt;, &lt;i&gt;, &lt;code&gt;</i>",
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.broadcasting)
    await callback.answer()


@router.message(AdminStates.broadcasting)
async def adm_broadcast_preview(message: Message, state: FSMContext) -> None:
    if not await is_admin(message.from_user.id):
        return
    await state.update_data(broadcast_text=message.text)

    async with async_session_factory() as session:
        total = await session.scalar(
            select(func.count(User.id)).where(User.subscription_status != "banned")
        )

    await message.answer(
        f"📣 <b>Предпросмотр рассылки</b>\n\n"
        f"{message.text}\n\n"
        f"<i>Будет отправлено {total} пользователям</i>",
        reply_markup=kb_confirm_broadcast(),
        parse_mode="HTML"
    )
    await state.set_state(AdminStates.confirm_broadcast)


@router.callback_query(AdminStates.confirm_broadcast, F.data == "adm:broadcast_confirm")
async def adm_broadcast_send(callback: CallbackQuery, state: FSMContext) -> None:
    if not await is_admin(callback.from_user.id):
        return
    data = await state.get_data()
    text = data.get("broadcast_text", "")
    await state.clear()

    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.subscription_status != "banned")
        )
        users = list(result.scalars().all())

    sent = 0
    failed = 0
    for user in users:
        try:
            await callback.bot.send_message(user.telegram_id, text, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1

    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ В меню", callback_data="adm:main")

    await callback.message.edit_text(
        f"✅ Рассылка завершена!\n\n"
        f"📨 Отправлено: {sent}\n"
        f"❌ Ошибок: {failed}",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Логи ошибок ──────────────────────────────────────────────────────────────

@router.callback_query(F.data == "adm:logs")
async def adm_logs(callback: CallbackQuery) -> None:
    if not await is_admin(callback.from_user.id):
        return
    try:
        with open("bot_errors.log", "r", encoding="utf-8") as f:
            lines = f.readlines()
        last = "".join(lines[-30:]) if lines else "Логов нет."
    except FileNotFoundError:
        last = "Файл логов не найден.\nНастрой logging в main.py."

    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Назад", callback_data="adm:main")

    await callback.message.edit_text(
        f"📋 <b>Последние ошибки</b>\n\n<pre>{last[-3000:]}</pre>",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()