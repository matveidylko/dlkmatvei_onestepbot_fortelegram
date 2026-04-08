import asyncio
import logging
from logging.handlers import RotatingFileHandler

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message

from app.config import settings
from app.database.session import create_tables
from app.handlers import events, focus, goals, habits, stats, tasks
from app.handlers.achievements import router as achievements_router
from app.handlers.admin import router as admin_router
from app.handlers.archive import router as archive_router
from app.handlers.briefing import router as briefing_router
from app.handlers.dialog import router as dialog_router
from app.handlers.edit import router as edit_router
from app.handlers.export import router as export_router
from app.handlers.language import router as language_router
from app.handlers.policy import router as policy_router
from app.handlers.referral import router as referral_router
from app.handlers.settings import router as settings_router
from app.handlers.start import router as start_router
from app.handlers.subtasks import router as subtasks_router
from app.handlers.tags import router as tags_router
from app.handlers.today import router as today_router
from app.handlers.payment import router as payment_router
from app.handlers.photo_tasks import router as photo_tasks_router
from app.handlers.daily_challenge import router as challenge_router
from app.handlers.feedback import router as feedback_router
from app.handlers.notifications import router as notifications_router
from app.handlers.buddy import router as buddy_router
from app.handlers.quick_input import router as quick_input_router
from app.handlers.week_plan import router as week_plan_router
from app.handlers.navigation import router as navigation_router
from app.handlers.anti_procrastination import router as antiprocr_router
from app.handlers.gamification import router as gamification_router
from app.handlers.coach import router as coach_router
from app.handlers.tutorial import router as tutorial_router
from app.handlers.bets import router as bets_router
from app.handlers.challenges import router as challenges_router
from app.handlers.ai_dialog import router as ai_dialog_router
from app.handlers.delete_account import router as delete_account_router
from app.handlers.streak_shield  import router as streak_shield_router
from app.handlers.heatmap        import router as heatmap_router
from app.handlers.ghost import router as ghost_router
from app.handlers.card import router as card_router
from app.handlers.social import router as social_router
from app.handlers.anti_procrastination import router as antiprocr_router
from app.handlers.habit_archive import router as habit_archive_router
from app.handlers.filter_sort import router as filter_sort_router
from app.keyboards.main_menu import kb_main_menu
from app.middlewares.rate_limit import RateLimitMiddleware
from app.utils.logger import setup_logging, get_logger
from app.middlewares.access import BanMiddleware, ThrottleMiddleware, UserMiddleware
from app.middlewares.error_handler import GlobalErrorMiddleware
from app.scheduler.jobs import get_scheduler, register_system_jobs, restore_all_jobs

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        RotatingFileHandler(
            "bot_errors.log", maxBytes=5 * 1024 * 1024,
            backupCount=3, encoding="utf-8"
        ),
    ],
)
logger = logging.getLogger(__name__)


async def main() -> None:
    # Авто-миграция SQLite: добавляет новые колонки в существующие таблицы
    await create_tables()  # сначала создаём таблицы
    from app.database.migrate import run_migrations
    await run_migrations()  # потом добавляем новые колонки

    bot = Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    dp = Dispatcher(storage=MemoryStorage())

    # Middlewares
    dp.update.outer_middleware(GlobalErrorMiddleware())
    dp.update.outer_middleware(RateLimitMiddleware())  # глобальный перехват ошибок
    dp.message.middleware(BanMiddleware())
    dp.callback_query.middleware(BanMiddleware())
    dp.message.middleware(ThrottleMiddleware(rate=0.7))
    dp.message.middleware(UserMiddleware())
    dp.callback_query.middleware(UserMiddleware())

    # Роутеры (порядок важен)
    dp.include_router(admin_router)
    dp.include_router(start_router)
    dp.include_router(policy_router)
    dp.include_router(language_router)
    dp.include_router(today_router)
    dp.include_router(goals.router)
    dp.include_router(habits.router)
    dp.include_router(tasks.router)
    dp.include_router(events.router)
    dp.include_router(focus.router)
    dp.include_router(stats.router)
    dp.include_router(referral_router)
    dp.include_router(settings_router)
    dp.include_router(briefing_router)
    dp.include_router(edit_router)
    dp.include_router(subtasks_router)
    dp.include_router(tags_router)
    dp.include_router(achievements_router)
    dp.include_router(archive_router)
    dp.include_router(export_router)
    dp.include_router(payment_router)
    dp.include_router(photo_tasks_router)
    dp.include_router(challenge_router)
    dp.include_router(feedback_router)
    dp.include_router(notifications_router)
    dp.include_router(buddy_router)
    dp.include_router(quick_input_router)
    dp.include_router(habit_archive_router)
    dp.include_router(filter_sort_router)
    dp.include_router(week_plan_router)
    dp.include_router(gamification_router)
    dp.include_router(coach_router)
    dp.include_router(antiprocr_router)
    dp.include_router(tutorial_router)
    dp.include_router(bets_router)
    dp.include_router(card_router)
    dp.include_router(social_router)
    dp.include_router(delete_account_router)
    dp.include_router(streak_shield_router)
    dp.include_router(heatmap_router)
    dp.include_router(ghost_router)
    dp.include_router(challenges_router)
    dp.include_router(ai_dialog_router)
    dp.include_router(dialog_router)  # последним — ловит все текстовые сообщения

    @dp.message(Command("menu"))
    async def cmd_menu(message: Message) -> None:
        from sqlalchemy import select
        from app.database.models import User
        from app.database.session import async_session_factory
        from app.i18n import t
        async with async_session_factory() as session:
            r = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
            user = r.scalar_one_or_none()
        lang = getattr(user, "language", "ru") if user else "ru"
        await message.answer(t("main_menu", lang), reply_markup=kb_main_menu(lang))

    @dp.message(Command("help"))
    async def cmd_help(message: Message) -> None:
        await message.answer(
            "📖 <b>Справка OneStep</b>\n\n"
            "/commands — полный список команд\n"
            "/today — план на день\n"
            "/ai — ИИ-ассистент\n"
            "/language — выбор языка\n"
            "/policy — политика использования\n"
            "/menu — главное меню",
            parse_mode="HTML",
            reply_markup=kb_main_menu()
        )

    @dp.callback_query(F.data == "back:main")
    async def back_main(callback) -> None:
        from sqlalchemy import select
        from app.database.models import User
        from app.database.session import async_session_factory
        from app.i18n import t
        async with async_session_factory() as session:
            r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
            user = r.scalar_one_or_none()
        lang       = getattr(user, "language", "ru") if user else "ru"
        is_premium = (user.subscription_status == "premium") if user else False
        name       = user.name if user and user.name else callback.from_user.first_name

        from datetime import datetime as _dt
        hour = _dt.now().hour
        if hour < 12:
            greet = "🌅 Доброе утро"
        elif hour < 17:
            greet = "☀️ Добрый день"
        elif hour < 21:
            greet = "🌆 Добрый вечер"
        else:
            greet = "🌙 Доброй ночи"

        disc = user.discipline_score if user and user.discipline_score else 50
        disc_bar = "█" * round(disc / 10) + "░" * (10 - round(disc / 10))

        text = (
            f"{greet}, <b>{name}</b>! 👋\n\n"
            f"💎 Discipline: <code>{disc_bar}</code> {disc}/100"
        )
        await callback.message.edit_text(text, reply_markup=kb_main_menu(lang, is_premium), parse_mode="HTML")
        await callback.answer()

    s = get_scheduler()
    register_system_jobs(bot)
    await restore_all_jobs(bot)
    s.start()
    logger.info(f"Bot started | Admins: {settings.ADMIN_IDS}")

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types(), drop_pending_updates=True)
    finally:
        s.shutdown()


if __name__ == "__main__":
    asyncio.run(main())