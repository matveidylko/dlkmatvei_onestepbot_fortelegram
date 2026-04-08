"""
habit_archive.py — Архив привычек

Когда привычка «удаляется» — она помечается is_active=False и уходит в архив.
Из архива можно:
- Просмотреть с сохранёнными стриками
- Восстановить (is_active=True)
- Удалить навсегда (физически из БД)
"""
from aiogram import F, Router
from aiogram.types import CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import Habit, User
from app.database.session import async_session_factory

router = Router()

PAGE_SIZE = 8


def kb_archive_list(habits: list[Habit], page: int = 0, has_next: bool = False):
    b = InlineKeyboardBuilder()
    for h in habits:
        streak_s = f" 🔥{h.streak_total}" if h.streak_total else ""
        b.button(
            text=f"📦 {h.action[:30]}{streak_s}",
            callback_data=f"harch_view:{h.id}"
        )
    # Пагинация
    nav = []
    if page > 0:
        nav.append(("◀️", f"harch_page:{page-1}"))
    if has_next:
        nav.append(("▶️", f"harch_page:{page+1}"))
    for label, cb in nav:
        b.button(text=label, callback_data=cb)
    b.button(text="◀️ Привычки", callback_data="menu:habits")
    b.adjust(1)
    return b.as_markup()


def kb_archive_item(habit_id: int):
    b = InlineKeyboardBuilder()
    b.button(text="♻️ Восстановить",    callback_data=f"harch_restore:{habit_id}")
    b.button(text="🗑 Удалить навсегда", callback_data=f"harch_delete:{habit_id}")
    b.button(text="◀️ Архив",           callback_data="harch_page:0")
    b.adjust(2, 1)
    return b.as_markup()


@router.callback_query(F.data == "menu:habit_archive")
async def show_habit_archive(callback: CallbackQuery) -> None:
    await _render_archive(callback, 0)


@router.callback_query(F.data.startswith("harch_page:"))
async def archive_page(callback: CallbackQuery) -> None:
    page = int(callback.data.split(":")[1])
    await _render_archive(callback, page)


async def _render_archive(callback: CallbackQuery, page: int) -> None:
    async with async_session_factory() as session:
        user_r = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = user_r.scalar_one_or_none()
        if not user:
            await callback.answer(); return

        habits_r = await session.execute(
            select(Habit)
            .where(Habit.user_id == user.id, Habit.is_active == False)
            .order_by(Habit.created_at.desc())
            .offset(page * PAGE_SIZE).limit(PAGE_SIZE + 1)
        )
        habits = list(habits_r.scalars().all())

    has_next = len(habits) > PAGE_SIZE
    habits = habits[:PAGE_SIZE]

    if not habits and page == 0:
        await callback.message.edit_text(
            "📦 <b>Архив привычек пуст</b>\n\n"
            "Удалённые привычки хранятся здесь — их можно восстановить.",
            reply_markup=_kb_back(),
            parse_mode="HTML"
        )
        await callback.answer(); return

    await callback.message.edit_text(
        f"📦 <b>Архив привычек</b>  (стр. {page+1})\n\n"
        f"<i>Все данные и стрики сохранены</i>",
        reply_markup=kb_archive_list(habits, page, has_next),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("harch_view:"))
async def view_archived_habit(callback: CallbackQuery) -> None:
    habit_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        h_r = await session.execute(select(Habit).where(Habit.id == habit_id))
        h   = h_r.scalar_one_or_none()

    if not h:
        await callback.answer("Не найдено"); return

    days_str = h.repeat_days or "каждый день"
    time_str = h.remind_at   or "—"

    consistency = round(h.streak_total / max(h.streak_total + h.skip_count, 1) * 100) if (h.streak_total + h.skip_count) > 0 else 0
    bar = "█" * round(consistency / 10) + "░" * (10 - round(consistency / 10))

    await callback.message.edit_text(
        f"📦 <b>{h.action}</b>  <i>(архив)</i>\n\n"
        f"🔥 Макс. серия: <b>{h.streak_total} дней</b>\n"
        f"❌ Пропусков: {h.skip_count}\n"
        f"<code>{bar}</code>  {consistency}% стабильность\n\n"
        f"⏰ Напоминание: {time_str}\n"
        f"📅 Дни: {days_str}",
        reply_markup=kb_archive_item(habit_id),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("harch_restore:"))
async def restore_habit(callback: CallbackQuery) -> None:
    habit_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        user_r = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = user_r.scalar_one_or_none()

        h_r = await session.execute(
            select(Habit).where(Habit.id == habit_id, Habit.user_id == user.id)
        )
        h = h_r.scalar_one_or_none()
        if not h:
            await callback.answer("Не найдено"); return

        # Лимит для free
        from app.middlewares.premium import can_add_habit
        ok, msg = await can_add_habit(session, user)
        if not ok:
            await callback.answer("Достигнут лимит привычек", show_alert=True); return

        h.is_active = True
        # Регистрируем напоминание если есть
        if h.remind_at:
            from app.scheduler.jobs import register_habit_reminder
            register_habit_reminder(callback.bot, h, user)
        await session.commit()

    await callback.answer(f"♻️ Привычка «{h.action}» восстановлена!")
    await callback.message.edit_text(
        f"♻️ <b>Восстановлено!</b>\n\n"
        f"🔥 <b>{h.action}</b> снова активна.\n"
        f"Прошлый стрик: {h.streak_total} дней сохранён.",
        reply_markup=_kb_back(),
        parse_mode="HTML"
    )


@router.callback_query(F.data.startswith("harch_delete:"))
async def delete_forever(callback: CallbackQuery) -> None:
    habit_id = int(callback.data.split(":")[1])
    async with async_session_factory() as session:
        user_r = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = user_r.scalar_one_or_none()
        h_r  = await session.execute(
            select(Habit).where(Habit.id == habit_id, Habit.user_id == user.id)
        )
        h = h_r.scalar_one_or_none()
        if h:
            name = h.action
            await session.delete(h)
            await session.commit()
            await callback.answer(f"🗑 «{name}» удалена навсегда")
        else:
            await callback.answer("Не найдено"); return

    await callback.message.edit_text(
        "🗑 Привычка удалена безвозвратно.",
        reply_markup=_kb_back(),
        parse_mode="HTML"
    )


def _kb_back():
    b = InlineKeyboardBuilder()
    b.button(text="📦 Архив",        callback_data="menu:habit_archive")
    b.button(text="🔥 Привычки",     callback_data="menu:habits")
    b.adjust(2)
    return b.as_markup()