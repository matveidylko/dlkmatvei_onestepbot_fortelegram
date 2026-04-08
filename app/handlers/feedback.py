"""
feedback.py — Связь с администратором + отзывы
/feedback — написать отзыв или вопрос
- Пользователь пишет отзыв → пересылается в личку админу
- Если отзыв подтверждён (реакция админа) → +7 дней Premium
- Баг-репорт / вопрос — просто пересылается
"""
import logging
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.config import settings
from app.database.models import User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.states.states import FeedbackStates

router = Router()
logger = logging.getLogger(__name__)

FEEDBACK_TYPES = {
    "review":   "⭐️ Отзыв о боте",
    "bug":      "🐛 Нашёл баг",
    "idea":     "💡 Идея / пожелание",
    "question": "❓ Вопрос",
}


def kb_feedback_type():
    b = InlineKeyboardBuilder()
    for key, label in FEEDBACK_TYPES.items():
        b.button(text=label, callback_data=f"fb_type:{key}")
    b.button(text="◀️ Назад", callback_data="back:main")
    b.adjust(2, 2, 1)
    return b.as_markup()


def kb_admin_review(user_id: int, tg_id: int):
    """Кнопки для админа при получении отзыва."""
    b = InlineKeyboardBuilder()
    b.button(text="⭐️ Дать 7 дней Premium", callback_data=f"admin_reward:{user_id}:{tg_id}")
    b.button(text="✅ Принято (без награды)",  callback_data=f"admin_ack:{user_id}")
    b.adjust(1)
    return b.as_markup()


# ─── /feedback ────────────────────────────────────────────────────────────────

@router.message(Command("feedback"))
async def cmd_feedback(message: Message) -> None:
    await message.answer(
        "📬 <b>Связь с администратором</b>\n\n"
        "Выбери тип обращения:",
        reply_markup=kb_feedback_type(),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "menu:feedback")
async def menu_feedback(callback: CallbackQuery) -> None:
    await callback.message.edit_text(
        "📬 <b>Связь с администратором</b>\n\n"
        "Выбери тип обращения:",
        reply_markup=kb_feedback_type(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Выбор типа ───────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("fb_type:"))
async def fb_type_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    fb_type = callback.data.split(":")[1]
    label   = FEEDBACK_TYPES.get(fb_type, "Сообщение")
    await state.update_data(fb_type=fb_type)

    prompts = {
        "review":   "⭐️ Напиши свой <b>отзыв</b> о боте — что нравится, что можно улучшить?\n\n<i>За развёрнутый отзыв можем подарить 7 дней Premium 🎁</i>",
        "bug":      "🐛 Опиши <b>баг</b> — что произошло, при каком действии, что ожидал?",
        "idea":     "💡 Поделись <b>идеей</b> — как сделать бота лучше?",
        "question": "❓ Напиши свой <b>вопрос</b>:",
    }

    await callback.message.edit_text(
        prompts.get(fb_type, "Напиши сообщение:"),
        parse_mode="HTML"
    )
    await state.set_state(FeedbackStates.entering_text)
    await callback.answer()


# ─── Приём текста и отправка админу ──────────────────────────────────────────

@router.message(FeedbackStates.entering_text)
async def fb_receive_text(message: Message, state: FSMContext) -> None:
    data    = await state.get_data()
    fb_type = data.get("fb_type", "question")
    label   = FEEDBACK_TYPES.get(fb_type, "Сообщение")
    text    = message.text.strip()

    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()

    name      = (user.name or message.from_user.first_name) if user else message.from_user.first_name
    username  = f"@{message.from_user.username}" if message.from_user.username else "нет username"
    tg_id     = message.from_user.id
    user_db_id = user.id if user else 0
    premium   = "⭐️ Premium" if user and user.subscription_status == "premium" else "Free"
    ts        = datetime.now().strftime("%d.%m.%Y %H:%M")

    # Пользователю
    await state.clear()
    await message.answer(
        "✅ <b>Сообщение отправлено!</b>\n\n"
        "Спасибо, что помогаешь делать бот лучше 🙏\n"
        f"{'<i>За отзыв мы можем подарить 7 дней Premium!</i>' if fb_type == 'review' else ''}",
        reply_markup=kb_main_menu(),
        parse_mode="HTML"
    )

    # Админу
    if not settings.ADMIN_IDS:
        return

    admin_text = (
        f"📬 <b>{label}</b>\n\n"
        f"👤 {name} ({username})\n"
        f"🆔 TG: <code>{tg_id}</code>\n"
        f"💎 {premium}\n"
        f"🕐 {ts}\n\n"
        f"<b>Текст:</b>\n{text}"
    )

    # Кнопки только для отзыва — остальное просто пересылаем
    markup = kb_admin_review(user_db_id, tg_id) if fb_type == "review" else None

    for admin_id in settings.ADMIN_IDS:
        try:
            await message.bot.send_message(
                admin_id,
                admin_text,
                reply_markup=markup,
                parse_mode="HTML"
            )
        except Exception as e:
            logger.error(f"Failed to send feedback to admin {admin_id}: {e}")


# ─── Админ: выдать Premium за отзыв ──────────────────────────────────────────

@router.callback_query(F.data.startswith("admin_reward:"))
async def admin_reward_premium(callback: CallbackQuery) -> None:
    if callback.from_user.id not in settings.ADMIN_IDS:
        await callback.answer("⛔️ Только для админов"); return

    parts   = callback.data.split(":")
    user_db_id = int(parts[1])
    tg_id      = int(parts[2])

    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.id == user_db_id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer("Пользователь не найден"); return
        user.subscription_status = "premium"
        await session.commit()

    # Уведомление пользователю
    try:
        await callback.bot.send_message(
            tg_id,
            "🎁 <b>Тебе подарили 7 дней Premium!</b>\n\n"
            "Администратор оценил твой отзыв и наградил тебя подпиской.\n"
            "Все Premium-функции уже доступны! ⭐️",
            reply_markup=kb_main_menu(),
            parse_mode="HTML"
        )
    except Exception as e:
        logger.error(f"Failed to notify user {tg_id}: {e}")

    await callback.message.edit_text(
        callback.message.text + "\n\n✅ <b>Premium выдан!</b>",
        parse_mode="HTML"
    )
    await callback.answer("✅ Premium выдан пользователю!")


@router.callback_query(F.data.startswith("admin_ack:"))
async def admin_ack(callback: CallbackQuery) -> None:
    if callback.from_user.id not in settings.ADMIN_IDS:
        await callback.answer("⛔️ Только для админов"); return
    await callback.message.edit_text(
        callback.message.text + "\n\n✅ <b>Принято</b>",
        parse_mode="HTML"
    )
    await callback.answer("✅ Отмечено")