"""
payment.py — Telegram Stars Premium + витрина преимуществ
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery, LabeledPrice, Message,
    PreCheckoutQuery,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()

PLANS = {
    "month":   {"stars": 150,  "days": 30,    "label": "1 месяц",    "price": "150 ⭐️"},
    "quarter": {"stars": 350,  "days": 90,    "label": "3 месяца",   "price": "350 ⭐️ −22%"},
    "forever": {"stars": 999,  "days": 36500, "label": "Навсегда",   "price": "999 ⭐️ 🔥"},
}

# Все преимущества Premium для витрины
PREMIUM_FEATURES = [
    ("♾️", "Безлимит",          "Привычки, цели, задачи без ограничений\n   <i>Free: 5 привычек, 3 цели, 20 задач</i>"),
    ("🤖", "ИИ-брифинг",        "Утренний план дня от ИИ каждое утро"),
    ("🧠", "ИИ-коуч",           "Персональный план развития каждую неделю"),
    ("📄", "PDF-отчёты",        "Полные отчёты с графиками и достижениями"),
    ("📅", "Google Calendar",   "Экспорт в .ics — задачи и привычки в календаре"),
    ("📝", "Notion-экспорт",    "Markdown с трекером привычек за 14 дней"),
    ("🪦", "Режим «Ставки»",    "Ставь реальные Stars на выполнение привычки"),
    ("📸", "Фото → Задачи",     "Снимай список дел — ИИ создаст задачи сам"),
    ("🎭", "18+ стиль",         "Режим жёсткой мотивации без цензуры"),
    ("💎", "Алмазная лига",     "Доступ к топ-лиге лидерборда"),
    ("⚡️", "Приоритет поддержки", "Ответ в течение 24 часов"),
]


def kb_premium_free():
    """Клавиатура для пользователей без Premium."""
    b = InlineKeyboardBuilder()
    b.button(text="⭐️ 1 месяц — 150 Stars",      callback_data="buy:month")
    b.button(text="⭐️ 3 месяца — 350 Stars −22%", callback_data="buy:quarter")
    b.button(text="👑 Навсегда — 999 Stars 🔥",   callback_data="buy:forever")
    b.button(text="🎁 Есть промокод",             callback_data="promo:enter")
    b.button(text="◀️ Меню",                      callback_data="back:main")
    b.adjust(1, 1, 1, 1, 1)
    return b.as_markup()


def kb_premium_active():
    """Клавиатура для Premium пользователей."""
    b = InlineKeyboardBuilder()
    b.button(text="🪦 Режим «Ставки»",  callback_data="menu:bets")
    b.button(text="🧠 ИИ-коуч",         callback_data="menu:coach")
    b.button(text="📤 Экспорт данных",  callback_data="menu:export")
    b.button(text="◀️ Меню",            callback_data="back:main")
    b.adjust(2, 1, 1)
    return b.as_markup()


def build_premium_showcase() -> str:
    """Строит красивую витрину всех Premium преимуществ."""
    lines = [
        "⭐️ <b>OneStep Premium</b>\n",
        "Всё что открывает Premium:\n",
    ]
    for icon, title, desc in PREMIUM_FEATURES:
        lines.append(f"{icon} <b>{title}</b>\n   {desc}\n")

    lines.append("\n<b>Тарифы:</b>")
    lines.append("• 1 месяц — <b>150 Stars</b>")
    lines.append("• 3 месяца — <b>350 Stars</b> <i>(−22%)</i>")
    lines.append("• Навсегда — <b>999 Stars</b> 🔥\n")
    lines.append("<i>Оплата через Telegram Stars — безопасно и мгновенно.</i>")
    return "\n".join(lines)


def build_premium_active_text(user: User) -> str:
    """Текст для активного Premium пользователя."""
    return (
        "⭐️ <b>Premium активен</b> ✅\n\n"
        "Все возможности открыты:\n\n" +
        "\n".join(f"{icon} {title}" for icon, title, _ in PREMIUM_FEATURES) +
        "\n\n<i>Спасибо за поддержку! 🙏</i>"
    )


@router.message(Command("premium"))
async def cmd_premium(message: Message):
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()

    if user and user.subscription_status == "premium":
        await message.answer(
            build_premium_active_text(user),
            reply_markup=kb_premium_active(),
            parse_mode="HTML"
        )
        return
    await message.answer(
        build_premium_showcase(),
        reply_markup=kb_premium_free(),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "menu:premium")
async def menu_premium(callback: CallbackQuery):
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()

    if user and user.subscription_status == "premium":
        await callback.message.edit_text(
            build_premium_active_text(user),
            reply_markup=kb_premium_active(),
            parse_mode="HTML"
        )
        await callback.answer("✅ Premium активен")
        return

    await callback.message.edit_text(
        build_premium_showcase(),
        reply_markup=kb_premium_free(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("buy:"))
async def buy_plan(callback: CallbackQuery):
    plan_id = callback.data.split(":")[1]
    plan    = PLANS.get(plan_id)
    if not plan:
        await callback.answer("Тариф не найден"); return

    await callback.bot.send_invoice(
        chat_id=callback.from_user.id,
        title="OneStep Premium",
        description=f"{plan['label']} — все функции без ограничений",
        payload=f"premium:{plan_id}",
        currency="XTR",
        prices=[LabeledPrice(label=f"Premium {plan['label']}", amount=plan["stars"])],
    )
    await callback.answer()


@router.pre_checkout_query(lambda q: q.invoice_payload.startswith("premium:"))
async def pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def successful_payment(message: Message):
    payload = message.successful_payment.invoice_payload
    if not payload.startswith("premium:"):
        return
    plan_id = payload.split(":")[1] if ":" in payload else "month"
    plan    = PLANS.get(plan_id, PLANS["month"])

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
        if user:
            user.subscription_status = "premium"
            await session.commit()

    period = "навсегда" if plan["days"] > 1000 else f"на {plan['days']} дней"
    await message.answer(
        f"🎉 <b>Premium активирован {period}!</b>\n\n"
        f"Открыто:\n" +
        "\n".join(f"{icon} {title}" for icon, title, _ in PREMIUM_FEATURES) +
        "\n\nСпасибо за поддержку! 🙏",
        reply_markup=kb_premium_active(),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "promo:enter")
async def promo_enter(callback: CallbackQuery) -> None:
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад", callback_data="menu:premium")
    await callback.message.edit_text(
        "🎁 <b>Промокод</b>\n\nНапиши промокод в чат:",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()