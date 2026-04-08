"""
streak_shield.py — Щит стрика 🧊

Глобальная защита: покупаешь N дней щита — и если пропустишь привычку,
стрик не обнуляется. Работает автоматически в nightly_check.

Стоимость:
  3 дня  — 50 XP  (бесплатно, за заработанные очки)
  7 дней — 150 XP
  14 дней — 300 XP
  3 дня  — 30 Stars (премиум-вариант, мгновенно)
  7 дней — 50 Stars
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message, LabeledPrice
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory
from app.services.gamification import award_xp

router = Router()

XP_PLANS = {
    "xp_3":  {"days": 3,  "xp": 50,  "label": "3 дня — 50 XP"},
    "xp_7":  {"days": 7,  "xp": 150, "label": "7 дней — 150 XP"},
    "xp_14": {"days": 14, "xp": 300, "label": "14 дней — 300 XP"},
}

STARS_PLANS = {
    "sh_3":  {"days": 3,  "stars": 30, "label": "3 дня — 30 Stars"},
    "sh_7":  {"days": 7,  "stars": 50, "label": "7 дней — 50 Stars"},
}


def kb_shield(user_xp: int, shield_days: int):
    b = InlineKeyboardBuilder()
    b.button(text=f"🧊 Активен: {shield_days} дн." if shield_days else "🔓 Щит не активен",
             callback_data="shield:status")

    b.button(text="━━ Купить за XP ━━", callback_data="shield:noop")
    for key, plan in XP_PLANS.items():
        can = "✅" if user_xp >= plan["xp"] else "❌"
        b.button(text=f"{can} {plan['label']}", callback_data=f"shield_xp:{key}")

    b.button(text="━━ Купить за Stars ━━", callback_data="shield:noop")
    for key, plan in STARS_PLANS.items():
        b.button(text=f"⭐️ {plan['label']}", callback_data=f"shield_stars:{key}")

    b.button(text="◀️ Меню", callback_data="back:main")
    b.adjust(1)
    return b.as_markup()


@router.message(Command("shield"))
async def cmd_shield(message: Message) -> None:
    await _show_shield(message, is_msg=True)


@router.callback_query(F.data == "menu:shield")
async def menu_shield(callback: CallbackQuery) -> None:
    await _show_shield(callback)
    await callback.answer()


async def _show_shield(event, is_msg: bool = False) -> None:
    tg_id = event.from_user.id
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == tg_id))
        user = r.scalar_one_or_none()
        if not user:
            return

    shield = user.streak_shield_days or 0
    xp     = user.xp or 0

    shield_line = (
        f"🧊 <b>Щит активен: {shield} дн.</b>\n"
        f"Твои стрики защищены от случайного пропуска."
        if shield else
        "🔓 <b>Щит не активен.</b>\n"
        "Один пропуск — и все стрики обнуляются."
    )

    text = (
        f"🧊 <b>Щит стрика</b>\n\n"
        f"{shield_line}\n\n"
        f"⭐️ Твой XP: <b>{xp}</b>\n\n"
        f"<b>Как работает:</b>\n"
        f"• Щит активируется глобально — защищает все привычки\n"
        f"• При пропуске стрик <b>не обнуляется</b>, щит тратит 1 день\n"
        f"• Несколько щитов суммируются"
    )
    kb = kb_shield(xp, shield)
    if is_msg:
        await event.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        await event.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "shield:noop")
async def shield_noop(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(F.data == "shield:status")
async def shield_status(callback: CallbackQuery) -> None:
    await callback.answer("Щит защищает все стрики при пропуске!", show_alert=True)


# ── Покупка за XP ────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("shield_xp:"))
async def shield_buy_xp(callback: CallbackQuery) -> None:
    key  = callback.data.split(":")[1]
    plan = XP_PLANS.get(key)
    if not plan:
        await callback.answer("Не найдено"); return

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return

        if (user.xp or 0) < plan["xp"]:
            await callback.answer(
                f"Недостаточно XP. Нужно {plan['xp']}, у тебя {user.xp}.",
                show_alert=True
            )
            return

        # Списываем XP и добавляем щит
        user.xp                 = (user.xp or 0) - plan["xp"]
        user.streak_shield_days = (user.streak_shield_days or 0) + plan["days"]
        user.streak_shield_total = (user.streak_shield_total or 0) + plan["days"]
        await session.commit()
        new_shield = user.streak_shield_days
        new_xp     = user.xp

    await callback.answer(f"🧊 +{plan['days']} дней щита!", show_alert=True)
    # Обновляем экран
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
    await callback.message.edit_text(
        f"🧊 <b>Щит стрика</b>\n\n"
        f"✅ Куплено <b>{plan['days']} дней</b> за {plan['xp']} XP\n\n"
        f"🧊 Щит активен: <b>{new_shield} дн.</b>\n"
        f"⭐️ XP: <b>{new_xp}</b>",
        reply_markup=kb_shield(new_xp, new_shield),
        parse_mode="HTML"
    )


# ── Покупка за Stars ─────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("shield_stars:"))
async def shield_buy_stars(callback: CallbackQuery) -> None:
    key  = callback.data.split(":")[1]
    plan = STARS_PLANS.get(key)
    if not plan:
        await callback.answer("Не найдено"); return

    await callback.bot.send_invoice(
        chat_id=callback.from_user.id,
        title=f"🧊 Щит стрика {plan['days']} дней",
        description=f"Защита всех стриков от пропуска на {plan['days']} дней",
        payload=f"shield:{key}",
        currency="XTR",
        prices=[LabeledPrice(label=f"Щит {plan['days']}д", amount=plan["stars"])],
    )
    await callback.answer()


@router.pre_checkout_query(lambda q: q.invoice_payload.startswith("shield:"))
async def shield_pre_checkout(query) -> None:
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def shield_paid(message: Message) -> None:
    payload = message.successful_payment.invoice_payload
    if not payload.startswith("shield:"):
        return
    key  = payload.split(":")[1]
    plan = STARS_PLANS.get(key)
    if not plan:
        return

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            return
        user.streak_shield_days  = (user.streak_shield_days or 0)  + plan["days"]
        user.streak_shield_total = (user.streak_shield_total or 0) + plan["days"]
        await session.commit()
        new_shield = user.streak_shield_days

    b = InlineKeyboardBuilder()
    b.button(text="🧊 Мой щит", callback_data="menu:shield")
    b.button(text="◀️ Меню",    callback_data="back:main")
    b.adjust(2)
    await message.answer(
        f"🧊 <b>Щит активирован!</b>\n\n"
        f"+{plan['days']} дней защиты.\n"
        f"Всего активно: <b>{new_shield} дн.</b>\n\n"
        f"Теперь пропуск не обнулит твои стрики.",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )