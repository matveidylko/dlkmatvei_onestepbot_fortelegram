"""
anti_procrastination.py — Система анти-прокрастинации

Когда пользователь пропускает привычку 2+ дней:
1. Бот спрашивает причину пропуска
2. Анализирует паттерн (в какой день недели чаще пропускает)
3. Предлагает триггер или упрощённую версию
4. Через ИИ генерирует персональный совет

Триггеры срабатывают из jobs.py при skip_count >= 2
"""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import Habit, HabitLog, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.utils.safe_parse import cb_int

router = Router()


class AntiProcStates(StatesGroup):
    choosing_reason = State()
    entering_custom = State()


SKIP_REASONS = {
    "no_time":    "⏰ Не хватило времени",
    "forgot":     "🤔 Забыл(а)",
    "no_energy":  "😴 Не было сил",
    "too_hard":   "😰 Слишком сложно",
    "no_mood":    "😕 Не было настроения",
    "other":      "✏️ Другая причина",
}

REASON_ADVICE = {
    "no_time":   ("⏱ Совет по времени",
                  "Попробуй привязать привычку к уже существующему ритуалу — "
                  "сразу после пробуждения, во время обеда или перед сном. "
                  "Даже 2 минуты лучше чем ноль."),
    "forgot":    ("🔔 Совет по напоминаниям",
                  "Поставь напоминание в боте — я напомню в нужное время. "
                  "Или положи физический якорь: стакан воды на столе = сигнал для привычки."),
    "no_energy": ("⚡️ Совет по энергии",
                  "Попробуй минимальную версию: вместо 30-минутной тренировки — "
                  "1 отжимание. Серьёзно. Начав, ты часто продолжишь."),
    "too_hard":  ("🎯 Совет по сложности",
                  "Упрости привычку до смешного минимума. "
                  "Цель — не результат, а сохранить серию. Потом усложнишь."),
    "no_mood":   ("💪 Совет по мотивации",
                  "Настроение — следствие действия, а не его причина. "
                  "Начни с 1 минуты, настроение придёт в процессе."),
    "other":     ("🤖 Персональный совет",
                  "Расскажи что мешает — я попробую помочь найти решение."),
}


def kb_skip_reasons(habit_id: int):
    b = InlineKeyboardBuilder()
    for key, label in SKIP_REASONS.items():
        b.button(text=label, callback_data=f"skip_reason:{habit_id}:{key}")
    b.button(text="❌ Пропустить", callback_data="back:main")
    b.adjust(2, 2, 2, 1)
    return b.as_markup()


def kb_after_reason(habit_id: int):
    b = InlineKeyboardBuilder()
    b.button(text="✅ Выполнить сейчас",   callback_data=f"done_habit:{habit_id}")
    b.button(text="⚡️ Упростить привычку", callback_data=f"simplify_habit:{habit_id}")
    b.button(text="🤖 ИИ-совет",           callback_data=f"ai_antiprocr:{habit_id}")
    b.button(text="◀️ Меню",               callback_data="back:main")
    b.adjust(2, 2)
    return b.as_markup()


# ─── Точка входа из уведомления ─────────────────────────────────────────────

@router.callback_query(F.data.startswith("why_skip:"))
async def ask_skip_reason(callback: CallbackQuery, state: FSMContext) -> None:
    habit_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        h = await session.get(Habit, habit_id)
    if not h:
        await state.clear()
        await callback.answer("Привычка не найдена", show_alert=True); return

    skip = h.skip_count or 0
    days_word = "день" if skip == 1 else "дня" if skip < 5 else "дней"

    await state.update_data(habit_id=habit_id)
    await callback.message.edit_text(
        f"🤔 <b>«{h.action}»</b>\n\n"
        f"Пропущено <b>{skip} {days_word}</b> подряд.\n\n"
        f"Что мешает выполнять?",
        reply_markup=kb_skip_reasons(habit_id),
        parse_mode="HTML"
    )
    await state.set_state(AntiProcStates.choosing_reason)
    await callback.answer()


@router.callback_query(AntiProcStates.choosing_reason, F.data.startswith("skip_reason:"))
async def handle_skip_reason(callback: CallbackQuery, state: FSMContext) -> None:
    parts   = callback.data.split(":")
    habit_id = cb_int(callback.data, 1)
    reason  = parts[2] if len(parts) > 2 else "other"

    async with async_session_factory() as session:
        h = await session.get(Habit, habit_id)
        # Анализируем паттерн пропусков
        pattern = await _analyze_skip_pattern(session, habit_id)

    if reason == "other":
        await callback.message.edit_text(
            "✏️ Опиши своими словами что мешает:",
            reply_markup=InlineKeyboardBuilder().button(
                text="❌ Отмена", callback_data="back:main"
            ).as_markup()
        )
        await state.update_data(habit_id=habit_id, reason=reason)
        await state.set_state(AntiProcStates.entering_custom)
        await callback.answer()
        return

    title, advice = REASON_ADVICE.get(reason, REASON_ADVICE["other"])
    pattern_line  = f"\n\n📊 <i>{pattern}</i>" if pattern else ""

    await callback.message.edit_text(
        f"<b>{title}</b>\n\n{advice}{pattern_line}",
        reply_markup=kb_after_reason(habit_id),
        parse_mode="HTML"
    )
    await state.clear()
    await callback.answer()


@router.message(AntiProcStates.entering_custom)
async def handle_custom_reason(message: Message, state: FSMContext) -> None:
    data     = await state.get_data()
    habit_id = data.get("habit_id", 0)
    reason   = message.text.strip()

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()
        h    = await session.get(Habit, habit_id)

    if not user or not h:
        await message.answer("Что-то пошло не так.", reply_markup=kb_main_menu())
        await state.clear(); return

    # ИИ-совет по причине
    advice = await _get_ai_advice(user, h, reason)

    await message.answer(
        f"🤖 <b>Персональный совет</b>\n\n{advice}",
        reply_markup=kb_after_reason(habit_id),
        parse_mode="HTML"
    )
    await state.clear()


# ─── Упрощение привычки ──────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("simplify_habit:"))
async def simplify_habit(callback: CallbackQuery) -> None:
    habit_id = cb_int(callback.data, 1)
    if not habit_id:
        await callback.answer("Ошибка данных"); return
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        h    = await session.get(Habit, habit_id)
    if not h or not user:
        await callback.answer("Не найдено"); return

    simplified = await _simplify_with_ai(user, h)

    b = InlineKeyboardBuilder()
    b.button(text="✅ Принять упрощение", callback_data=f"done_habit:{habit_id}")
    b.button(text="◀️ Назад",             callback_data="back:main")
    b.adjust(1)

    await callback.message.edit_text(
        f"⚡️ <b>Упрощённая версия</b>\n\n"
        f"Вместо: <s>{h.action}</s>\n\n"
        f"Попробуй сегодня: <b>{simplified}</b>\n\n"
        f"<i>Главное — не прерывать серию. Потом вернёшься к полной версии.</i>",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── ИИ-совет ────────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("ai_antiprocr:"))
async def ai_antiprocrastination(callback: CallbackQuery) -> None:
    habit_id = cb_int(callback.data, 1)
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        h    = await session.get(Habit, habit_id)
        pattern = await _analyze_skip_pattern(session, habit_id)
    if not h or not user:
        await callback.answer("Не найдено"); return

    await callback.message.edit_text("🤖 Думаю…")
    advice = await _get_ai_advice(user, h, f"пропуск {h.skip_count} дней. {pattern}")

    b = InlineKeyboardBuilder()
    b.button(text="✅ Выполнить сейчас", callback_data=f"done_habit:{habit_id}")
    b.button(text="◀️ Меню",             callback_data="back:main")
    b.adjust(2)

    await callback.message.edit_text(
        f"🤖 <b>ИИ-совет</b>\n\n{advice}",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Вспомогательные функции ─────────────────────────────────────────────────

async def _analyze_skip_pattern(session, habit_id: int) -> str:
    """Анализирует в какие дни чаще пропускают привычку."""
    from datetime import date, timedelta
    from collections import Counter

    month_ago = date.today() - timedelta(days=28)
    logs_r = await session.execute(
        select(HabitLog).where(
            HabitLog.habit_id  == habit_id,
            HabitLog.date      >= month_ago,
            HabitLog.completed == False,
        )
    )
    skips = list(logs_r.scalars().all())
    if len(skips) < 3:
        return ""

    DAYS_RU = ["пн","вт","ср","чт","пт","сб","вс"]
    day_counts = Counter(s.date.weekday() for s in skips)
    worst_day  = day_counts.most_common(1)[0]
    if worst_day[1] >= 2:
        return f"Чаще всего пропускаешь в {DAYS_RU[worst_day[0]]} ({worst_day[1]} раза за месяц)"
    return ""


async def _get_ai_advice(user: User, habit: Habit, context: str) -> str:
    """Генерирует персональный ИИ-совет."""
    try:
        from app.config import settings
        if not settings.GROQ_API_KEY:
            return "Совет: начни с минимальной версии привычки — даже 1 минута сохраняет серию."

        from app.services.ai_service import STYLE_DESCRIPTION
        import httpx

        style = STYLE_DESCRIPTION.get(user.style, "нейтральный")
        prompt = (
            f"Пользователь пропускает привычку «{habit.action}». "
            f"Причина/контекст: {context}. "
            f"Стрик был: {habit.streak_current} дней. "
            f"Дай ОДИН конкретный совет (2-3 предложения) как возобновить. "
            f"Стиль: {style}. Без вступлений."
        )
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                json={"model": "llama-3.3-70b-versatile",
                      "messages": [{"role": "user", "content": prompt}],
                      "max_tokens": 150, "temperature": 0.6}
            )
        return r.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return "Начни с минимальной версии привычки — даже 1 минута сохраняет серию и психологический импульс."


async def _simplify_with_ai(user: User, habit: Habit) -> str:
    """Предлагает упрощённую версию привычки."""
    try:
        from app.config import settings
        if not settings.GROQ_API_KEY:
            return _simple_fallback(habit.action)

        import httpx
        prompt = (
            f"Привычка: «{habit.action}». "
            f"Предложи ОДНУ упрощённую версию которую можно выполнить за 1-2 минуты. "
            f"Только название без пояснений. Максимум 8 слов."
        )
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                json={"model": "llama-3.3-70b-versatile",
                      "messages": [{"role": "user", "content": prompt}],
                      "max_tokens": 30, "temperature": 0.5}
            )
        return r.json()["choices"][0]["message"]["content"].strip().strip('"')
    except Exception:
        return _simple_fallback(habit.action)


def _simple_fallback(action: str) -> str:
    """Fallback упрощение без ИИ."""
    action_lower = action.lower()
    if any(w in action_lower for w in ["бег", "тренировк", "спорт", "отжим"]):
        return "5 приседаний прямо сейчас"
    if any(w in action_lower for w in ["чита", "книг"]):
        return "Прочитать 1 страницу"
    if any(w in action_lower for w in ["медитац", "дыхан"]):
        return "3 глубоких вдоха"
    if any(w in action_lower for w in ["вод", "выпить"]):
        return "1 стакан воды"
    return f"{action} — только 2 минуты"