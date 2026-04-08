"""
delete_account.py — GDPR-compliant удаление аккаунта

/delete_account → подтверждение → полная чистка всех данных пользователя.
Удаляется: пользователь, привычки, задачи, цели, события, фокус-сессии,
настроение, заметки, статистика, достижения, buddy, ИИ-история и т.д.
Stars-транзакции НЕ удаляются (хранятся у Telegram).
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import delete, select

from app.database.models import (
    Achievement, AIMessage, Bet, BuddyChallenge, BuddyChallengeLog,
    BuddyPair, ChallengeParticipant, CoachPlan, DailyNote, DailyStats,
    Event, FocusSession, Goal, Habit, HabitLog, MessageHistory, MoodLog,
    PublicChallenge, Referral, SeasonChallenge, Subtask, Task, User,
)
from app.database.session import async_session_factory

router = Router()


class DeleteStates(StatesGroup):
    confirming = State()
    typing_confirm = State()


CONFIRM_WORD = "УДАЛИТЬ"


def kb_delete_confirm():
    b = InlineKeyboardBuilder()
    b.button(text="✍️ Ввести подтверждение", callback_data="del:type_confirm")
    b.button(text="❌ Отмена",               callback_data="del:cancel")
    b.adjust(1)
    return b.as_markup()


def kb_delete_cancel():
    b = InlineKeyboardBuilder()
    b.button(text="❌ Отмена", callback_data="del:cancel")
    return b.as_markup()


@router.message(Command("delete_account"))
async def cmd_delete_account(message: Message, state: FSMContext) -> None:
    await state.set_state(DeleteStates.confirming)
    await message.answer(
        "🗑 <b>Удаление аккаунта</b>\n\n"
        "Это действие <b>необратимо</b>. Будут удалены:\n\n"
        "• Все привычки и история выполнения\n"
        "• Все задачи, цели и события\n"
        "• Фокус-сессии и статистика\n"
        "• Достижения, XP, уровень\n"
        "• Buddy-пары и челленджи\n"
        "• История ИИ-диалога\n"
        "• Ставки и профиль\n\n"
        "⚠️ <b>Stars-транзакции</b> хранятся у Telegram и не удаляются.\n\n"
        "Для подтверждения нажми кнопку ниже:",
        reply_markup=kb_delete_confirm(),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "del:type_confirm")
async def del_type_confirm(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(DeleteStates.typing_confirm)
    await callback.message.edit_text(
        f"Напиши слово <code>{CONFIRM_WORD}</code> для подтверждения удаления:",
        reply_markup=kb_delete_cancel(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "del:cancel")
async def del_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Меню", callback_data="back:main")
    await callback.message.edit_text(
        "✅ Удаление отменено. Твои данные в безопасности.",
        reply_markup=b.as_markup()
    )
    await callback.answer()


@router.message(DeleteStates.typing_confirm)
async def del_execute(message: Message, state: FSMContext) -> None:
    if message.text.strip().upper() != CONFIRM_WORD:
        await message.answer(
            f"❌ Неверное слово. Напиши <code>{CONFIRM_WORD}</code> (заглавными):",
            reply_markup=kb_delete_cancel(),
            parse_mode="HTML"
        )
        return

    await state.clear()
    tg_id = message.from_user.id

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == tg_id))
        user = r.scalar_one_or_none()
        if not user:
            await message.answer("Аккаунт не найден.")
            return

        uid = user.id

        # Удаляем всё каскадно в правильном порядке (FK constraints)
        await session.execute(delete(AIMessage).where(AIMessage.user_id == uid))
        await session.execute(delete(DailyNote).where(DailyNote.user_id == uid))
        await session.execute(delete(MoodLog).where(MoodLog.user_id == uid))
        await session.execute(delete(DailyStats).where(DailyStats.user_id == uid))
        await session.execute(delete(Achievement).where(Achievement.user_id == uid))
        await session.execute(delete(SeasonChallenge).where(SeasonChallenge.user_id == uid))
        await session.execute(delete(CoachPlan).where(CoachPlan.user_id == uid))
        await session.execute(delete(Bet).where(Bet.user_id == uid))
        await session.execute(delete(ChallengeParticipant).where(ChallengeParticipant.user_id == uid))

        # Публичные челленджи пользователя — участников тоже чистим
        chs_r = await session.execute(
            select(PublicChallenge).where(PublicChallenge.creator_id == uid)
        )
        for ch in chs_r.scalars():
            await session.execute(
                delete(ChallengeParticipant).where(ChallengeParticipant.challenge_id == ch.id)
            )
        await session.execute(delete(PublicChallenge).where(PublicChallenge.creator_id == uid))

        # Buddy
        await session.execute(delete(BuddyChallengeLog).where(
            BuddyChallengeLog.challenge_id.in_(
                select(BuddyChallenge.id).where(
                    BuddyChallenge.pair_id.in_(
                        select(BuddyPair.id).where(
                            (BuddyPair.user1_id == uid) | (BuddyPair.user2_id == uid)
                        )
                    )
                )
            )
        ))
        await session.execute(delete(BuddyChallenge).where(
            BuddyChallenge.pair_id.in_(
                select(BuddyPair.id).where(
                    (BuddyPair.user1_id == uid) | (BuddyPair.user2_id == uid)
                )
            )
        ))
        await session.execute(delete(BuddyPair).where(
            (BuddyPair.user1_id == uid) | (BuddyPair.user2_id == uid)
        ))

        # Задачи и подзадачи
        tasks_r = await session.execute(select(Task).where(Task.user_id == uid))
        task_ids = [t.id for t in tasks_r.scalars()]
        if task_ids:
            await session.execute(delete(Subtask).where(Subtask.task_id.in_(task_ids)))
        await session.execute(delete(Task).where(Task.user_id == uid))

        # Привычки и логи
        habits_r = await session.execute(select(Habit).where(Habit.user_id == uid))
        habit_ids = [h.id for h in habits_r.scalars()]
        if habit_ids:
            await session.execute(delete(HabitLog).where(HabitLog.habit_id.in_(habit_ids)))
        await session.execute(delete(Habit).where(Habit.user_id == uid))

        # Остальное
        await session.execute(delete(Goal).where(Goal.user_id == uid))
        await session.execute(delete(Event).where(Event.user_id == uid))
        await session.execute(delete(FocusSession).where(FocusSession.user_id == uid))
        await session.execute(delete(MessageHistory).where(MessageHistory.user_id == uid))
        await session.execute(delete(Referral).where(
            (Referral.referrer_id == uid) | (Referral.referred_id == uid)
        ))

        # Наконец — сам пользователь
        await session.delete(user)
        await session.commit()

    await message.answer(
        "✅ <b>Аккаунт удалён.</b>\n\n"
        "Все твои данные удалены из OneStep.\n"
        "Если захочешь вернуться — просто напиши /start.\n\n"
        "Удачи! 👋",
        parse_mode="HTML"
    )