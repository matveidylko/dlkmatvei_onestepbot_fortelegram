"""
coach.py — Хендлер ИИ-коуча

menu:coach  — текущий план + история
coach:regen — перегенерировать план
coach:ask   — задать вопрос коучу по плану
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.config import settings
from app.database.models import CoachPlan, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()


class CoachStates(StatesGroup):
    asking = State()


def kb_coach(has_plan: bool = True):
    b = InlineKeyboardBuilder()
    if has_plan:
        b.button(text="🔄 Новый план",     callback_data="coach:regen")
        b.button(text="💬 Задать вопрос",  callback_data="coach:ask")
        b.button(text="📅 История планов", callback_data="coach:history")
    else:
        b.button(text="✨ Сгенерировать",  callback_data="coach:regen")
    b.button(text="◀️ Меню",              callback_data="back:main")
    if has_plan:
        b.adjust(2, 1, 1)
    else:
        b.adjust(1, 1)
    return b.as_markup()


@router.message(Command("coach"))
async def cmd_coach(message: Message) -> None:
    await _show_coach(message, is_message=True)


@router.callback_query(F.data == "menu:coach")
async def menu_coach(callback: CallbackQuery) -> None:
    await _show_coach(callback)
    await callback.answer()


async def _show_coach(event, is_message: bool = False) -> None:
    tg_id = event.from_user.id if is_message else event.from_user.id

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == tg_id))
        user = r.scalar_one_or_none()
        if not user:
            text = "Сначала /start"
            if is_message:
                await event.answer(text)
            else:
                await event.message.edit_text(text)
            return

        # Ищем план текущей недели
        from datetime import date as _d, timedelta as _td
        today      = _d.today()
        week_start = today - _td(days=today.weekday())
        plan_r = await session.execute(
            select(CoachPlan).where(
                CoachPlan.user_id    == user.id,
                CoachPlan.week_start == week_start,
                CoachPlan.is_active  == True,
            )
        )
        plan = plan_r.scalar_one_or_none()

    if plan:
        text = (
            f"🤖 <b>ИИ-коуч</b>  ·  неделя с {week_start.strftime('%d.%m')}\n\n"
            + plan.plan_text
        )
        kb = kb_coach(has_plan=True)
    else:
        text = (
            "🤖 <b>ИИ-коуч</b>\n\n"
            "У тебя пока нет плана на эту неделю.\n"
            "Нажми <b>«Сгенерировать»</b> — ИИ проанализирует твой прогресс "
            "и составит персональный план развития."
        )
        kb = kb_coach(has_plan=False)

    if is_message:
        await event.answer(text, reply_markup=kb, parse_mode="HTML")
    else:
        await event.message.edit_text(text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "coach:regen")
async def coach_regen(callback: CallbackQuery) -> None:
    if not settings.GROQ_API_KEY:
        await callback.answer("ИИ не настроен — добавь GROQ_API_KEY в .env", show_alert=True)
        return

    await callback.message.edit_text("🧠 Анализирую твой прогресс и составляю план…")
    await callback.answer()

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        if not user:
            return

        try:
            from app.services.coach_service import get_or_generate_coach_plan
            plan = await get_or_generate_coach_plan(session, user, settings.GROQ_API_KEY, force=True)
        except Exception as e:
            await callback.message.edit_text(
                f"❌ Не удалось сгенерировать план: {e}",
                reply_markup=kb_main_menu()
            )
            return

    from datetime import date as _d, timedelta as _td
    week_start = _d.today() - _td(days=_d.today().weekday())
    text = (
        f"🤖 <b>ИИ-коуч</b>  ·  неделя с {week_start.strftime('%d.%m')}\n\n"
        + plan.plan_text
    )
    await callback.message.edit_text(text, reply_markup=kb_coach(has_plan=True), parse_mode="HTML")


@router.callback_query(F.data == "coach:ask")
async def coach_ask_start(callback: CallbackQuery, state: FSMContext) -> None:
    b = InlineKeyboardBuilder()
    b.button(text="❌ Отмена", callback_data="menu:coach")
    await callback.message.edit_text(
        "💬 <b>Вопрос коучу</b>\n\n"
        "Напиши вопрос о своём плане, привычках или целях:",
        reply_markup=b.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(CoachStates.asking)
    await callback.answer()


@router.message(CoachStates.asking)
async def coach_ask_answer(message: Message, state: FSMContext) -> None:
    if not settings.GROQ_API_KEY:
        await message.answer("ИИ не настроен.", reply_markup=kb_main_menu())
        await state.clear(); return

    await message.answer("🧠 Думаю…")

    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()

        # Получаем текущий план для контекста
        from datetime import date as _d, timedelta as _td
        week_start = _d.today() - _td(days=_d.today().weekday())
        plan_r = await session.execute(
            select(CoachPlan).where(
                CoachPlan.user_id    == user.id,
                CoachPlan.week_start == week_start,
                CoachPlan.is_active  == True,
            )
        )
        plan = plan_r.scalar_one_or_none()

    plan_context = plan.plan_text if plan else "Плана пока нет."
    from app.services.ai_service import STYLE_DESCRIPTION
    import httpx

    style = STYLE_DESCRIPTION.get(user.style, "нейтральный")
    prompt = (
        f"Ты персональный ИИ-коуч.\n"
        f"Текущий план пользователя:\n{plan_context}\n\n"
        f"Вопрос: {message.text}\n\n"
        f"Стиль: {style}. Ответь конкретно, 2-4 предложения."
    )

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r2 = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                json={"model": "llama-3.3-70b-versatile",
                      "messages": [{"role": "user", "content": prompt}],
                      "max_tokens": 300, "temperature": 0.5}
            )
            answer = r2.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        answer = f"Ошибка: {e}"

    b = InlineKeyboardBuilder()
    b.button(text="💬 Ещё вопрос",  callback_data="coach:ask")
    b.button(text="◀️ К плану",     callback_data="menu:coach")
    b.adjust(2)

    await message.answer(f"🤖 {answer}", reply_markup=b.as_markup(), parse_mode="HTML")
    await state.clear()


@router.callback_query(F.data == "coach:history")
async def coach_history(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        r    = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = r.scalar_one_or_none()
        plans_r = await session.execute(
            select(CoachPlan)
            .where(CoachPlan.user_id == user.id)
            .order_by(CoachPlan.week_start.desc())
            .limit(5)
        )
        plans = list(plans_r.scalars().all())

    if not plans:
        await callback.answer("История пуста", show_alert=True); return

    lines = ["📅 <b>История планов</b>\n"]
    for p in plans:
        status = "✅" if not p.is_active else "📍"
        lines.append(f"{status} Неделя с {p.week_start.strftime('%d.%m.%Y')}  ·  <i>{p.focus_area or '—'}</i>")

    b = InlineKeyboardBuilder()
    for p in plans[:3]:
        b.button(text=f"📋 {p.week_start.strftime('%d.%m')}", callback_data=f"coach:view:{p.id}")
    b.button(text="◀️ Назад", callback_data="menu:coach")
    b.adjust(3, 1)

    await callback.message.edit_text(
        "\n".join(lines), reply_markup=b.as_markup(), parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("coach:view:"))
async def coach_view_plan(callback: CallbackQuery) -> None:
    plan_id = int(callback.data.split(":")[2])
    async with async_session_factory() as session:
        r = await session.execute(select(CoachPlan).where(CoachPlan.id == plan_id))
        plan = r.scalar_one_or_none()

    if not plan:
        await callback.answer("Не найдено"); return

    b = InlineKeyboardBuilder()
    b.button(text="◀️ История", callback_data="coach:history")
    await callback.message.edit_text(
        f"📋 Неделя с {plan.week_start.strftime('%d.%m.%Y')}\n\n{plan.plan_text}",
        reply_markup=b.as_markup(), parse_mode="HTML"
    )
    await callback.answer()