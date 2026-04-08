"""
start.py — Онбординг 2.0
Шаги: purpose → style → name → timezone → предложение привычек → выбор привычек → старт
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User, UserStyle
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.services.onboarding_suggestions import get_suggestions
from app.services.habit_service import create_habit

router = Router()


class OnboardingStates(StatesGroup):
    choosing_language = State()  # новый первый шаг
    choosing_purpose  = State()
    choosing_style    = State()
    entering_name     = State()
    choosing_timezone = State()
    choosing_habits   = State()


PURPOSE_LABELS = {
    "study":    "📚 Учёба",
    "work":     "💼 Работа",
    "self_dev": "🌱 Саморазвитие",
    "chaos":    "🌀 Навести порядок",
    "other":    "✨ Другое",
}
STYLE_LABELS = {
    "soft":    "🤗 Мягкий — поддержка и забота",
    "neutral": "😐 Нейтральный — по делу",
    "hard":    "💪 Жёсткий — без отмазок",
}
TIMEZONES = {
    "utc3":  "🏙 Москва (UTC+3)",
    "utc5":  "🏔 Екатеринбург (UTC+5)",
    "utc7":  "🌲 Новосибирск (UTC+7)",
    "utc8":  "🦅 Иркутск (UTC+8)",
    "utc10": "🌊 Владивосток (UTC+10)",
    "utc0":  "🌍 UTC+0",
}
STYLE_GREET = {
    UserStyle.soft:      "Рад тебя видеть! 🤗 Поддержу тебя на каждом шагу.",
    UserStyle.neutral:   "Всё настроено. Начнём работу.",
    UserStyle.hard:      "Без лирики — настроим и начнём действовать.",
}


LANG_LABELS = {
    "ru": "🇷🇺 Русский",
    "by": "🇧🇾 Беларуская",
    "en": "🇬🇧 English",
}

def kb_language_onboarding():
    b = InlineKeyboardBuilder()
    for k, v in LANG_LABELS.items():
        b.button(text=v, callback_data=f"ob_lang:{k}")
    b.adjust(1)
    return b.as_markup()


def kb_purpose():
    b = InlineKeyboardBuilder()
    for k, v in PURPOSE_LABELS.items():
        b.button(text=v, callback_data=f"purpose:{k}")
    b.adjust(2)
    return b.as_markup()


def kb_style():
    b = InlineKeyboardBuilder()
    for k, v in STYLE_LABELS.items():
        b.button(text=v, callback_data=f"ob_style:{k}")
    b.adjust(1)
    return b.as_markup()


def kb_timezone():
    b = InlineKeyboardBuilder()
    for k, v in TIMEZONES.items():
        b.button(text=v, callback_data=f"tz:{k}")
    b.adjust(2)
    return b.as_markup()


def kb_habit_suggestions(suggestions: list[dict], selected: list[int]) -> object:
    """Клавиатура выбора предложенных привычек с чекбоксами."""
    b = InlineKeyboardBuilder()
    for i, s in enumerate(suggestions):
        check = "✅ " if i in selected else "⬜️ "
        b.button(text=f"{check}{s['action']}", callback_data=f"ob_habit:{i}")
    b.button(text="➕ Добавить свою",   callback_data="ob_habit:custom")
    b.button(text="🚀 Начать!",         callback_data="ob_habit:done")
    b.adjust(1)
    return b.as_markup()


# ─── /start ───────────────────────────────────────────────────────────────────

@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext) -> None:
    # Обработка реферального кода
    args = message.text.split()
    ref_code = None
    if len(args) > 1 and args[1].startswith("ref_"):
        ref_code = args[1][4:]

    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = result.scalar_one_or_none()

    if user:
        from datetime import date as _d
        from sqlalchemy import select as _sel
        from app.database.models import DailyStats as _DS, Habit as _H, HabitLog as _HL
        today = _d.today()
        async with async_session_factory() as _s:
            stats_r = await _s.execute(
                _sel(_DS).where(_DS.user_id == user.id, _DS.date == today)
            )
            stats = stats_r.scalar_one_or_none()
            habits_r = await _s.execute(
                _sel(_H).where(_H.user_id == user.id, _H.is_active == True)
            )
            all_habits = list(habits_r.scalars().all())
            done_ids: set = set()
            if all_habits:
                logs_r = await _s.execute(
                    _sel(_HL.habit_id).where(
                        _HL.habit_id.in_([h.id for h in all_habits]),
                        _HL.date == today, _HL.completed == True
                    )
                )
                done_ids = set(logs_r.scalars().all())

        done_h  = len(done_ids)
        total_h = len(all_habits)
        done_t  = stats.completed_tasks if stats else 0

        # Мини-статус дня
        if total_h > 0:
            pct = round(done_h / total_h * 100)
            bar = "█" * round(pct / 10) + "░" * (10 - round(pct / 10))
            status = f"\n\n<code>{bar}</code> {done_h}/{total_h} привычек"
            if done_t: status += f"  ·  ✅ {done_t} задач"
        else:
            status = ""

        name = user.name or message.from_user.first_name
        await message.answer(
            f"👋 <b>{name}</b>{status}",
            reply_markup=kb_main_menu(is_premium=user.subscription_status == "premium"),
            parse_mode="HTML"
        )
        return

    if ref_code:
        await state.update_data(ref_code=ref_code)

    await message.answer(
        "👋 Hi! / Привет! / Вітаю!\n\n"
        "Я <b>OneStep</b> — твой личный ассистент для привычек и целей.\n\n"
        "Choose language / Выбери язык / Абярыце мову:",
        reply_markup=kb_language_onboarding(),
        parse_mode="HTML"
    )
    await state.set_state(OnboardingStates.choosing_language)




# ─── Шаг 0: Язык ──────────────────────────────────────────────────────────────

@router.callback_query(OnboardingStates.choosing_language, F.data.startswith("ob_lang:"))
async def step_language(callback: CallbackQuery, state: FSMContext) -> None:
    lang = callback.data.split(":")[1]
    await state.update_data(language=lang)
    label = LANG_LABELS.get(lang, "RU")

    greet = {
        "ru": "👋 Привет! Я <b>OneStep</b>\n\nПомогу выстроить привычки, достичь целей и стать лучше каждый день.\n\n<b>Зачем ты здесь?</b>",
        "by": "👋 Вітаю! Я <b>OneStep</b>\n\nДапамагу выбудаваць звычкі і дасягнуць мэт.\n\n<b>Навошта ты тут?</b>",
        "en": "👋 Hey! I\'m <b>OneStep</b>\n\nI\'ll help you build habits and achieve your goals.\n\n<b>What brings you here?</b>",
    }.get(lang, "👋 Привет! <b>Зачем ты здесь?</b>")

    await callback.message.edit_text(greet, reply_markup=kb_purpose(), parse_mode="HTML")
    await state.set_state(OnboardingStates.choosing_purpose)
    await callback.answer()

# ─── Шаг 1: Цель ──────────────────────────────────────────────────────────────

@router.callback_query(OnboardingStates.choosing_purpose, F.data.startswith("purpose:"))
async def step_purpose(callback: CallbackQuery, state: FSMContext) -> None:
    purpose = callback.data.split(":")[1]
    await state.update_data(purpose=purpose)
    await callback.message.edit_text(
        f"Отлично! Цель: <b>{PURPOSE_LABELS[purpose]}</b>\n\n"
        "Как мне общаться с тобой?",
        reply_markup=kb_style(),
        parse_mode="HTML"
    )
    await state.set_state(OnboardingStates.choosing_style)
    await callback.answer()


# ─── Шаг 2: Стиль ─────────────────────────────────────────────────────────────

@router.callback_query(OnboardingStates.choosing_style, F.data.startswith("ob_style:"))
async def step_style(callback: CallbackQuery, state: FSMContext) -> None:
    style = callback.data.split(":")[1]
    await state.update_data(style=style)
    await callback.message.edit_text(
        f"Стиль: <b>{STYLE_LABELS[style]}</b>\n\n"
        "Как тебя зовут? Напиши имя:",
        parse_mode="HTML"
    )
    await state.set_state(OnboardingStates.entering_name)
    await callback.answer()


# ─── Шаг 3: Имя ───────────────────────────────────────────────────────────────

@router.message(OnboardingStates.entering_name)
async def step_name(message: Message, state: FSMContext) -> None:
    name = message.text.strip()[:50]
    await state.update_data(name=name)
    await message.answer(
        f"Приятно, <b>{name}</b>! 🙌\n\nВыбери часовой пояс:",
        reply_markup=kb_timezone(),
        parse_mode="HTML"
    )
    await state.set_state(OnboardingStates.choosing_timezone)


# ─── Шаг 4: Часовой пояс ─────────────────────────────────────────────────────

@router.callback_query(OnboardingStates.choosing_timezone, F.data.startswith("tz:"))
async def step_timezone(callback: CallbackQuery, state: FSMContext) -> None:
    tz = callback.data.split(":")[1]
    data = await state.get_data()
    style_enum = UserStyle(data["style"])

    # Сохраняем пользователя
    async with async_session_factory() as session:
        user = User(
            telegram_id=callback.from_user.id,
            username=callback.from_user.username,
            name=data["name"],
            purpose=data["purpose"],
            style=style_enum,
            timezone=tz,
            language=data.get("language", "ru"),
            discipline_score=50,
        )
        session.add(user)
        await session.commit()

        # Обрабатываем реферальный код
        if data.get("ref_code"):
            try:
                from app.services.referral_service import process_referral
                await process_referral(session, user, data["ref_code"])
            except Exception:
                pass

        # Регистрируем персональный брифинг
        try:
            from app.scheduler.jobs import register_user_morning_briefing
            register_user_morning_briefing(callback.bot, user)
        except Exception:
            pass

    # Предлагаем привычки
    suggestions = get_suggestions(data["purpose"])
    await state.update_data(timezone=tz, selected_habits=[])

    greet = STYLE_GREET.get(style_enum, "")
    await callback.message.edit_text(
        f"✅ <b>Профиль создан!</b>\n\n{greet}\n\n"
        f"Я подобрал привычки специально для твоей цели.\n"
        f"<b>Выбери с чего начнёшь</b> (можно несколько):",
        reply_markup=kb_habit_suggestions(suggestions, []),
        parse_mode="HTML"
    )
    await state.set_state(OnboardingStates.choosing_habits)
    await callback.answer()


# ─── Шаг 5: Выбор привычек ────────────────────────────────────────────────────

@router.callback_query(OnboardingStates.choosing_habits, F.data.startswith("ob_habit:"))
async def step_habits(callback: CallbackQuery, state: FSMContext) -> None:
    value = callback.data.split(":")[1]
    data  = await state.get_data()
    purpose = data.get("purpose", "other")
    suggestions = get_suggestions(purpose)
    selected = data.get("selected_habits", [])

    if value == "done":
        # Сохраняем выбранные привычки
        async with async_session_factory() as session:
            result = await session.execute(
                select(User).where(User.telegram_id == callback.from_user.id)
            )
            user = result.scalar_one_or_none()
            created = 0
            for i in selected:
                if i < len(suggestions):
                    s = suggestions[i]
                    await create_habit(
                        session, user_id=user.id,
                        action=s["action"],
                        remind_at=s.get("remind_at"),
                        repeat_days=s.get("repeat"),
                    )
                    # Регистрируем напоминание
                    habit_result = await session.execute(
                        select(__import__('app.database.models', fromlist=['Habit']).Habit)
                        .where(__import__('app.database.models', fromlist=['Habit']).Habit.user_id == user.id)
                        .order_by(__import__('app.database.models', fromlist=['Habit']).Habit.id.desc())
                    )
                    habit = habit_result.scalars().first()
                    if habit:
                        from app.scheduler.jobs import register_habit_reminder
                        register_habit_reminder(callback.bot, habit, user)
                    created += 1

        await state.clear()
        msg = f"🚀 Отлично! Добавлено {created} привычек.\n\n" if created else "Хорошо, начнём с нуля.\n\n"
        greet = STYLE_GREET.get(user.style, "Всё готово!")
        await callback.message.edit_text(
            f"{msg}<b>{greet}</b>\n\nДобро пожаловать в OneStep 🚀",
            reply_markup=kb_main_menu(is_premium=user.subscription_status == "premium"),
            parse_mode="HTML"
        )

    elif value == "custom":
        # Переходим в обычное добавление привычки
        await state.clear()
        from app.states.states import HabitStates
        await callback.message.edit_text(
            "🔥 Напиши <b>название своей привычки</b>:",
            parse_mode="HTML"
        )
        await state.set_state(HabitStates.entering_action)

    else:
        # Тоггл выбора
        idx = int(value)
        if idx in selected:
            selected.remove(idx)
        else:
            selected.append(idx)
        await state.update_data(selected_habits=selected)
        await callback.message.edit_reply_markup(
            reply_markup=kb_habit_suggestions(suggestions, selected)
        )

    await callback.answer()