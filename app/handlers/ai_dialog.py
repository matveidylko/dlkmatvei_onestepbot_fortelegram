"""
ai_dialog.py — ИИ-диалог 2.0 с памятью о пользователе

В отличие от coach:ask — это полноценный чат где ИИ:
- Помнит последние 20 сообщений диалога
- Знает статистику пользователя (привычки, стрики, цели)
- Знает архетип, уровень, имя, стиль общения
- Может отвечать на любые вопросы о продуктивности
- Даёт советы основанные на реальных данных пользователя

Команды:
  /ai или /chat — открыть диалог
  /ai_clear     — очистить историю
"""
from datetime import date as date_type, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select, func

from app.config import settings
from app.database.models import (
    AIMessage, CoachPlan, Goal, Habit, HabitLog, Task, User
)
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.services.ai_service import STYLE_DESCRIPTION

router = Router()

MAX_HISTORY   = 20    # последних сообщений в контексте
MAX_TOKENS    = 600   # макс токенов в ответе
SYSTEM_PROMPT = """Ты — персональный ИИ-ассистент продуктивности в приложении OneStep.
Ты знаешь данные пользователя и помогаешь с привычками, задачами, целями и мотивацией.
Отвечай коротко и по делу (3-5 предложений). Не используй markdown — только чистый текст.
Если не знаешь ответа — скажи честно."""


class AIDialogStates(StatesGroup):
    chatting = State()


# ─── Клавиатуры ──────────────────────────────────────────────────────────────

def kb_ai_dialog(in_chat: bool = False):
    b = InlineKeyboardBuilder()
    if not in_chat:
        b.button(text="💬 Начать чат",      callback_data="ai:start")
        b.button(text="🗑 Очистить память",  callback_data="ai:clear")
        b.button(text="📊 Мой профиль",     callback_data="ai:profile")
    else:
        b.button(text="⏹ Завершить чат",    callback_data="ai:stop")
        b.button(text="🗑 Очистить память",  callback_data="ai:clear")
    b.button(text="◀️ Меню",               callback_data="back:main")
    b.adjust(2, 1) if not in_chat else b.adjust(2, 1)
    return b.as_markup()


# ─── Команды ─────────────────────────────────────────────────────────────────

@router.message(Command("ai"))
@router.message(Command("chat"))
async def cmd_ai(message: Message, state: FSMContext) -> None:
    await _show_ai_main(message, state, is_msg=True)


@router.callback_query(F.data == "menu:ai")
async def menu_ai(callback: CallbackQuery, state: FSMContext) -> None:
    await _show_ai_main(callback, state)
    await callback.answer()


async def _show_ai_main(event, state: FSMContext, is_msg: bool = False) -> None:
    tg_id = event.from_user.id
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == tg_id))
        user = r.scalar_one_or_none()
        history_count_r = await session.execute(
            select(func.count(AIMessage.id)).where(AIMessage.user_id == user.id)
        ) if user else None
        history_count = history_count_r.scalar() if history_count_r else 0

    archetype_line = ""
    if user and user.archetype:
        from app.services.dna_service import ARCHETYPES
        a = ARCHETYPES.get(user.archetype, {})
        archetype_line = f"\n🧬 Архетип: {a.get('name', user.archetype)}"

    text = (
        "🤖 <b>ИИ-диалог</b>\n\n"
        "Я знаю твои привычки, цели и статистику.\n"
        "Спрашивай про продуктивность, мотивацию или просто поговори.\n"
        + archetype_line +
        f"\n\n💬 Сообщений в памяти: <b>{min(history_count, MAX_HISTORY)}</b>"
        "\n\n<i>Нажми «Начать чат» и просто пиши</i>"
    )
    kb = kb_ai_dialog(in_chat=False)
    if is_msg:
        await event.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        await event.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


# ─── Старт / стоп чата ───────────────────────────────────────────────────────

@router.callback_query(F.data == "ai:start")
async def ai_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AIDialogStates.chatting)
    await callback.message.edit_text(
        "💬 <b>Чат активен</b>\n\n"
        "Пиши любой вопрос. Я отвечу с учётом твоих данных.\n\n"
        "<i>Примеры:</i>\n"
        "• «Какие мои самые слабые привычки?»\n"
        "• «Посоветуй как улучшить утренний ритуал»\n"
        "• «Почему я постоянно пропускаю тренировки?»",
        reply_markup=kb_ai_dialog(in_chat=True),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "ai:stop")
async def ai_stop(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await _show_ai_main(callback, state)
    await callback.answer("Чат завершён")


@router.callback_query(F.data == "ai:clear")
async def ai_clear(callback: CallbackQuery, state: FSMContext) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if user:
            msgs = await session.execute(
                select(AIMessage).where(AIMessage.user_id == user.id)
            )
            for m in msgs.scalars():
                await session.delete(m)
            await session.commit()
    await state.clear()
    await callback.answer("🗑 Память очищена", show_alert=True)
    await _show_ai_main(callback, state)


# ─── Профиль для ИИ ──────────────────────────────────────────────────────────

@router.callback_query(F.data == "ai:profile")
async def ai_profile(callback: CallbackQuery) -> None:
    """Показывает что именно знает ИИ о пользователе."""
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer(); return
        ctx = await _build_user_context(session, user)

    b = InlineKeyboardBuilder()
    b.button(text="◀️ Назад", callback_data="menu:ai")
    await callback.message.edit_text(
        f"📋 <b>Что знает ИИ о тебе</b>\n\n<code>{ctx[:1500]}</code>",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Обработка сообщений ─────────────────────────────────────────────────────

@router.message(AIDialogStates.chatting)
async def ai_chat_message(message: Message, state: FSMContext) -> None:
    # Если команда — выходим из чата и пропускаем дальше
    if message.text and message.text.startswith("/"):
        await state.clear()
        # Не блокируем команду — пусть обрабатывается своим хендлером
        await message.answer("💬 Чат завершён. Обрабатываю команду…")
        return

    if not settings.GROQ_API_KEY:
        await message.answer(
            "⚠️ ИИ не настроен. Добавь GROQ_API_KEY в .env",
            reply_markup=kb_ai_dialog()
        )
        await state.clear(); return

    user_text = message.text.strip() if message.text else ""
    if not user_text:
        await message.answer("Напиши текстовое сообщение.")
        return

    # Typing indicator
    thinking = await message.answer("🤖 Думаю…")

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            await thinking.delete()
            return

        # Сохраняем сообщение пользователя
        user_msg = AIMessage(
            user_id=user.id,
            role="user",
            content=user_text,
        )
        session.add(user_msg)
        await session.flush()

        # Загружаем историю
        history_r = await session.execute(
            select(AIMessage)
            .where(AIMessage.user_id == user.id)
            .order_by(AIMessage.created_at.desc())
            .limit(MAX_HISTORY)
        )
        history = list(reversed(history_r.scalars().all()))

        # Строим контекст пользователя
        user_ctx = await _build_user_context(session, user)

    # Формируем messages для API
    messages = [
        {"role": "system", "content": f"{SYSTEM_PROMPT}\n\n{user_ctx}"}
    ]
    for msg in history[:-1]:  # без последнего (мы только что добавили)
        messages.append({"role": msg.role, "content": msg.content})
    messages.append({"role": "user", "content": user_text})

    # Запрос к Groq
    try:
        import httpx
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": messages,
                    "max_tokens": MAX_TOKENS,
                    "temperature": 0.65,
                }
            )
        data    = resp.json()
        ai_text = data["choices"][0]["message"]["content"].strip()
        tokens  = data.get("usage", {}).get("completion_tokens", 0)

    except Exception as e:
        await thinking.delete()
        await message.answer(
            "⚠️ Ошибка связи с ИИ. Попробуй ещё раз.",
            reply_markup=kb_ai_dialog(in_chat=True)
        )
        return

    # Сохраняем ответ ИИ
    async with async_session_factory() as session:
        ai_msg = AIMessage(
            user_id=user.id,
            role="assistant",
            content=ai_text,
            tokens=tokens,
        )
        session.add(ai_msg)

        # Чистим старые сообщения если > MAX_HISTORY*2
        count_r = await session.execute(
            select(func.count(AIMessage.id)).where(AIMessage.user_id == user.id)
        )
        total = count_r.scalar() or 0
        if total > MAX_HISTORY * 2:
            old_r = await session.execute(
                select(AIMessage)
                .where(AIMessage.user_id == user.id)
                .order_by(AIMessage.created_at.asc())
                .limit(total - MAX_HISTORY * 2)
            )
            for m in old_r.scalars():
                await session.delete(m)
        await session.commit()

    # Отвечаем
    await thinking.delete()
    b = InlineKeyboardBuilder()
    b.button(text="⏹ Завершить",      callback_data="ai:stop")
    b.button(text="🗑 Очистить память", callback_data="ai:clear")
    b.adjust(2)
    await message.answer(
        f"🤖 {ai_text}",
        reply_markup=b.as_markup(),
        parse_mode=None  # без HTML — ИИ может генерировать < > символы
    )


# ─── Контекст пользователя для ИИ ────────────────────────────────────────────

async def _build_user_context(session, user: User) -> str:
    """Собирает краткую справку о пользователе для системного промпта."""
    today = date_type.today()
    d7    = today - timedelta(days=6)

    # Привычки
    habits_r = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    habits = list(habits_r.scalars())

    # Выполнено за 7 дней
    if habits:
        done_r = await session.execute(
            select(func.count(HabitLog.id)).where(
                HabitLog.habit_id.in_([h.id for h in habits]),
                HabitLog.date      >= d7,
                HabitLog.completed == True,
            )
        )
        done_7 = done_r.scalar() or 0
        max_possible = len(habits) * 7
        habit_pct = round(done_7 / max_possible * 100) if max_possible else 0
    else:
        done_7 = habit_pct = 0

    top_habits = sorted(habits, key=lambda h: h.streak_current or 0, reverse=True)[:3]
    weak_habits = [h for h in habits if (h.skip_count or 0) >= 2]

    # Задачи
    tasks_r = await session.execute(
        select(func.count(Task.id)).where(
            Task.user_id == user.id,
            Task.is_done == True,
        )
    )
    tasks_done = tasks_r.scalar() or 0

    overdue_r = await session.execute(
        select(func.count(Task.id)).where(
            Task.user_id  == user.id,
            Task.is_done  == False,
            Task.deadline <  today,
            Task.deadline.isnot(None),
        )
    )
    tasks_overdue = overdue_r.scalar() or 0

    # Цели
    goals_r = await session.execute(
        select(Goal).where(Goal.user_id == user.id, Goal.is_active == True)
    )
    goals = list(goals_r.scalars())

    # Архетип
    from app.services.dna_service import ARCHETYPES
    archetype_name = ARCHETYPES.get(user.archetype or "", {}).get("name", "неизвестен")
    style_name     = STYLE_DESCRIPTION.get(user.style, "нейтральный")

    lines = [
        f"=== ПРОФИЛЬ ПОЛЬЗОВАТЕЛЯ ===",
        f"Имя: {user.name or 'не указано'}",
        f"Уровень: {user.level}, XP: {user.xp}, Лига: {user.league}",
        f"Архетип: {archetype_name}",
        f"Стиль общения: {style_name}",
        f"",
        f"=== ПРИВЫЧКИ ===",
        f"Активных: {len(habits)}",
        f"Выполнение за 7 дней: {habit_pct}% ({done_7}/{len(habits)*7})",
    ]

    if top_habits:
        lines.append("Топ стрики: " + ", ".join(
            f"{h.action}(🔥{h.streak_current})" for h in top_habits
        ))
    if weak_habits:
        lines.append("Проблемные: " + ", ".join(h.action for h in weak_habits[:3]))

    lines += [
        f"",
        f"=== ЗАДАЧИ ===",
        f"Выполнено всего: {tasks_done}",
        f"Просрочено: {tasks_overdue}",
        f"",
        f"=== ЦЕЛИ ===",
    ]

    if goals:
        for g in goals[:4]:
            lines.append(f"• {g.title} — {g.progress or 0}%")
    else:
        lines.append("Нет активных целей")

    lines.append(f"\nДата: {today.strftime('%d.%m.%Y')}")

    return "\n".join(lines)