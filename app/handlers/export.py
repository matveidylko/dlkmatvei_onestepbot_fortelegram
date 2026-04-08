"""
export.py — Хендлер экспорта данных
/export — выбор формата и типа данных
"""
import io
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu
from app.services.export_service import generate_csv, generate_pdf
from app.services.integrations import generate_ical, generate_notion_md, generate_full_csv_zip

router = Router()


def kb_export():
    b = InlineKeyboardBuilder()
    b.button(text="📄 PDF — полный отчёт",       callback_data="export:pdf:full")
    b.button(text="📅 iCal — Google Calendar",   callback_data="export:ical:events")
    b.button(text="📝 Notion Markdown",          callback_data="export:notion:full")
    b.button(text="📦 ZIP — все данные (CSV)",   callback_data="export:zip:full")
    b.button(text="📊 CSV — привычки",           callback_data="export:csv:habits")
    b.button(text="📊 CSV — задачи",             callback_data="export:csv:tasks")
    b.button(text="◀️ Меню",                     callback_data="back:main")
    b.adjust(1, 1, 2, 2, 1)
    return b.as_markup()


@router.message(Command("export"))
async def cmd_export(message: Message) -> None:
    await message.answer(
        "📤 <b>Экспорт данных</b>\n\n"
        "Выбери формат и что экспортировать:",
        reply_markup=kb_export(),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "menu:export")
async def menu_export(callback: CallbackQuery) -> None:
    await callback.message.edit_text(
        "📤 <b>Экспорт данных</b>\n\n"
        "Выбери формат и что экспортировать:",
        reply_markup=kb_export(),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("export:"))
async def do_export(callback: CallbackQuery) -> None:
    _, fmt, data_type = callback.data.split(":")
    await callback.answer("⏳ Генерирую файл...")
    await callback.message.edit_text("⏳ Подготавливаю файл, подожди...")

    async with async_session_factory() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = result.scalar_one_or_none()
        if not user:
            await callback.message.edit_text("Сначала /start")
            return

        try:
            if fmt == "pdf":
                from app.middlewares.premium import can_use_pdf, kb_upgrade
                ok, msg = await can_use_pdf(user)
                if not ok:
                    await callback.message.edit_text(msg, reply_markup=kb_upgrade(), parse_mode="HTML")
                    return
                data = await generate_pdf(session, user)
                filename = f"onestep_report_{user.telegram_id}.pdf"
                file = BufferedInputFile(data, filename=filename)
                await callback.message.answer_document(
                    file,
                    caption="📄 <b>Твой отчёт OneStep</b>\n\nВсе данные: цели, привычки, задачи, достижения.",
                    parse_mode="HTML"
                )
            elif fmt == "ical":
                data = await generate_ical(session, user, days_ahead=30)
                filename = f"onestep_{user.telegram_id}.ics"
                file = BufferedInputFile(data, filename=filename)
                await callback.message.answer_document(
                    file,
                    caption="📅 <b>Календарь OneStep</b>\n\nИмпортируй в Google Calendar:\n<i>Настройки → Добавить календарь → Импорт</i>",
                    parse_mode="HTML"
                )
            elif fmt == "notion":
                data = await generate_notion_md(session, user)
                filename = f"onestep_notion_{user.telegram_id}.md"
                file = BufferedInputFile(data, filename=filename)
                await callback.message.answer_document(
                    file,
                    caption="📝 <b>Notion Markdown</b>\n\nВставляй напрямую в Notion через импорт Markdown.",
                    parse_mode="HTML"
                )
            elif fmt == "zip":
                data = await generate_full_csv_zip(session, user)
                filename = f"onestep_data_{user.telegram_id}.zip"
                file = BufferedInputFile(data, filename=filename)
                await callback.message.answer_document(
                    file,
                    caption="📦 <b>Полный экспорт данных</b>\n\nВнутри: habits.csv, tasks.csv, goals.csv, stats.csv, mood.csv",
                    parse_mode="HTML"
                )
            else:  # csv
                data = await generate_csv(session, user, data_type)
                names = {"habits": "привычки", "tasks": "задачи", "goals": "цели", "full": "все_данные"}
                filename = f"onestep_{names.get(data_type, data_type)}_{user.telegram_id}.csv"
                file = BufferedInputFile(data, filename=filename)
                await callback.message.answer_document(
                    file,
                    caption=f"📊 <b>Экспорт: {names.get(data_type, data_type)}</b>\n\nОткрывай в Excel или Google Sheets.",
                    parse_mode="HTML"
                )

            await callback.message.edit_text(
                "✅ Файл готов! Смотри выше.",
                reply_markup=kb_main_menu()
            )

        except Exception as e:
            await callback.message.edit_text(
                f"❌ Ошибка при генерации файла.\n<code>{e}</code>",
                reply_markup=kb_main_menu(),
                parse_mode="HTML"
            )