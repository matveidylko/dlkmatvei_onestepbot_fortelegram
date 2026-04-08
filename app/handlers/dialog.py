"""
dialog.py - ИИ-ассистент с историей между сессиями
- session_id генерируется при каждом открытии диалога
- История текущей сессии + резюме прошлых в контексте
- При выходе — автоматическое резюме сессии
- Кнопка "История" — последние 5 сессий
- Кнопка "Очистить" — удалить всю историю
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.config import settings
from app.database.models import User
from app.database.session import async_session_factory
from app.i18n import t
from app.keyboards.main_menu import kb_main_menu
from app.services.ai_service import analyze_progress, chat
from app.services.history_service import ( clear_history, get_history_overview, new_session_id, summarize_and_close_session,)

router = Router()


class DialogStates(StatesGroup):
    chatting = State()


def kb_dialog(lang: str = "ru"):
    b = InlineKeyboardBuilder()
    b.button(text=t("btn_analyze",   lang), callback_data="ai:analyze")
    b.button(text="🗂 История",             callback_data="ai:history")
    b.button(text=t("btn_exit_chat", lang), callback_data="ai:exit")
    b.adjust(2, 1)
    return b.as_markup()


def kb_history_menu():
    b = InlineKeyboardBuilder()
    b.button(text="🗑 Очистить историю", callback_data="ai:clear_history")
    b.button(text="◀️ Назад",            callback_data="ai:back_to_chat")
    b.adjust(1)
    return b.as_markup()


def kb_quick_reply(lang: str = "ru"):
    b = InlineKeyboardBuilder()
    b.button(text="🤖 Продолжить диалог", callback_data="menu:ai")
    b.button(text="◀️ Меню",              callback_data="back:main")
    b.adjust(2)
    return b.as_markup()


async def _get_user(session, tg_id: int):
    r = await session.execute(select(User).where(User.telegram_id == tg_id))
    return r.scalar_one_or_none()


def _greeting(user, fallback: str, session_id: str) -> str:
    name = (user.name or fallback) if user else fallback
    lang = getattr(user, "language", "ru") if user else "ru"
    base = t("ai_greeting", lang, name=name)
    return f"{base}\n\n<i>🔑 Сессия: {session_id}</i>"


# ─── Открыть диалог ───────────────────────────────────────────────────────────

@router.message(Command("ai"))
async def cmd_ai(message: Message, state: FSMContext) -> None:
    if not settings.GROQ_API_KEY:
        await message.answer("❌ GROQ_API_KEY не настроен"); return
    sid = new_session_id()
    await state.update_data(session_id=sid)
    async with async_session_factory() as session:
        user = await _get_user(session, message.from_user.id)
    lang = getattr(user, "language", "ru") if user else "ru"
    await state.set_state(DialogStates.chatting)
    await message.answer(_greeting(user, message.from_user.first_name, sid),
                         reply_markup=kb_dialog(lang), parse_mode="HTML")


@router.callback_query(F.data == "menu:ai")
async def menu_ai(callback: CallbackQuery, state: FSMContext) -> None:
    if not settings.GROQ_API_KEY:
        await callback.message.edit_text("❌ GROQ_API_KEY не настроен", reply_markup=kb_main_menu())
        await callback.answer(); return
    sid = new_session_id()
    await state.update_data(session_id=sid)
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
    lang = getattr(user, "language", "ru") if user else "ru"
    await state.set_state(DialogStates.chatting)
    await callback.message.edit_text(_greeting(user, callback.from_user.first_name, sid),
                                     reply_markup=kb_dialog(lang), parse_mode="HTML")
    await callback.answer()


# ─── Анализ прогресса ─────────────────────────────────────────────────────────

@router.callback_query(F.data == "ai:analyze")
async def ai_analyze(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.edit_text("⏳ Анализирую прогресс...")
    await callback.answer()
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        if not user:
            await callback.message.edit_text("Сначала /start"); return
        text = await analyze_progress(session, user, settings.GROQ_API_KEY)
    lang = getattr(user, "language", "ru")
    await callback.message.edit_text(f"📊 <b>Анализ прогресса</b>\n\n{text}",
                                     reply_markup=kb_dialog(lang), parse_mode="HTML")


# ─── История сессий ───────────────────────────────────────────────────────────

@router.callback_query(F.data == "ai:history")
async def ai_history(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        if not user:
            await callback.answer(); return
        overview = await get_history_overview(session, user.id)

    if not overview:
        await callback.answer("История пуста — начни диалог!", show_alert=True)
        return

    lines = ["🗂 <b>История диалогов</b>\n"]
    for i, s in enumerate(overview, 1):
        ts = s["timestamp"].strftime("%d.%m %H:%M") if s["timestamp"] else "—"
        lines.append(f"<b>{i}. {ts}</b> · {s['msg_count']} сообщ.")
        lines.append(f"<i>{s['summary'][:120]}...</i>" if len(s['summary']) > 120 else f"<i>{s['summary']}</i>")
        lines.append("")

    await callback.message.edit_text(
        "\n".join(lines), reply_markup=kb_history_menu(), parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "ai:back_to_chat")
async def ai_back_to_chat(callback: CallbackQuery, state: FSMContext) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
    lang = getattr(user, "language", "ru") if user else "ru"
    data = await state.get_data()
    sid  = data.get("session_id", "—")
    await callback.message.edit_text(
        f"🤖 Продолжаем диалог\n<i>Сессия: {sid}</i>",
        reply_markup=kb_dialog(lang), parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data == "ai:clear_history")
async def ai_clear_history(callback: CallbackQuery) -> None:
    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        if not user:
            await callback.answer(); return
        count = await clear_history(session, user.id)
    lang = getattr(user, "language", "ru")
    await callback.message.edit_text(
        f"🗑 <b>История очищена</b>\n\nУдалено {count} сообщений.",
        reply_markup=kb_main_menu(lang), parse_mode="HTML"
    )
    await callback.answer("✅ История удалена")


# ─── Выход из диалога — сохраняем резюме ─────────────────────────────────────

@router.callback_query(F.data == "ai:exit")
async def ai_exit(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    sid  = data.get("session_id")
    await state.clear()

    async with async_session_factory() as session:
        user = await _get_user(session, callback.from_user.id)
        # Генерируем резюме в фоне если сессия была длинной
        if sid and user and settings.GROQ_API_KEY:
            import asyncio
            asyncio.create_task(
                _bg_summarize(user.id, sid, settings.GROQ_API_KEY)
            )

    lang = getattr(user, "language", "ru") if user else "ru"
    await callback.message.edit_text(t("main_menu", lang), reply_markup=kb_main_menu(lang))
    await callback.answer()


async def _bg_summarize(user_id: int, session_id: str, groq_api_key: str) -> None:
    """Генерирует резюме сессии в фоне после выхода."""
    try:
        async with async_session_factory() as session:
            await summarize_and_close_session(session, user_id, session_id, groq_api_key)
    except Exception:
        pass


# ─── Диалог (активный режим) ──────────────────────────────────────────────────

@router.message(DialogStates.chatting, F.text)
async def ai_chat(message: Message, state: FSMContext) -> None:
    await message.bot.send_chat_action(message.chat.id, "typing")
    data = await state.get_data()
    sid  = data.get("session_id")

    async with async_session_factory() as session:
        user = await _get_user(session, message.from_user.id)
        if not user:
            await message.answer("Сначала /start"); return
        reply = await chat(session, user, message.text, settings.GROQ_API_KEY, session_id=sid)

    lang = getattr(user, "language", "ru")
    await message.answer(f"🤖 {reply}", reply_markup=kb_dialog(lang), parse_mode="HTML")


# ─── Любое сообщение вне FSM → ИИ отвечает автоматически ────────────────────

@router.message(F.text & ~F.text.startswith("/"))
async def ai_any_message(message: Message, state: FSMContext) -> None:
    """Перехватывает любое текстовое сообщение вне активного FSM."""
    if not settings.GROQ_API_KEY:
        return
    current = await state.get_state()
    if current is not None:
        return

    await message.bot.send_chat_action(message.chat.id, "typing")

    # Для авто-ответов вне диалога — используем общую сессию "auto"
    async with async_session_factory() as session:
        user = await _get_user(session, message.from_user.id)
        if not user:
            return
        reply = await chat(
            session, user, message.text,
            settings.GROQ_API_KEY,
            session_id="auto"
        )

    lang = getattr(user, "language", "ru")
    await message.answer(f"🤖 {reply}", reply_markup=kb_quick_reply(lang), parse_mode="HTML")