"""
policy.py — Политика использования и полный список команд
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

router = Router()

POLICY_TEXT = """📜 <b>Политика использования OneStep</b>

<b>1. Данные пользователя</b>
Мы храним только данные необходимые для работы бота: Telegram ID, имя, настройки, привычки, задачи, цели и события. Данные не передаются третьим лицам.

<b>2. ИИ-функции</b>
Для ИИ-функций (брифинг, анализ, советы) запросы отправляются через Groq API. Содержимое запросов не сохраняется на серверах Groq после обработки.

<b>3. Подписка Premium</b>
Premium открывает расширенные функции: PDF-отчёты, утренний брифинг, неограниченные привычки/цели/задачи. Оплата производится через Telegram Stars.

<b>4. Реферальная программа</b>
За каждого приглашённого пользователя начисляется 7 дней Premium. Злоупотребление системой ведёт к блокировке.

<b>5. Ограничения</b>
Запрещено использование бота для спама, автоматических запросов и любых действий нарушающих правила Telegram.

<b>6. Удаление данных</b>
Для удаления всех данных напиши <code>/deletedata</code> или обратись к администратору.

<b>7. Контакт</b>
По вопросам и предложениям: @your_support_username"""

COMMANDS_TEXT = """📖 <b>Все команды OneStep</b>

<b>Основные</b>
/start — запуск и онбординг
/menu — главное меню
/help — краткая справка
/commands — этот список

<b>Контент</b>
/today — план на сегодня 📅
/briefing — утренний брифинг ☀️ <i>(Premium)</i>
/stats — статистика
/achievements — достижения 🏅
/archive — архив выполненного 📦
/tags — просмотр по тегам 🏷

<b>Управление</b>
/settings — настройки профиля ⚙️
/export — экспорт данных 📤
/ref — реферальная программа 👥
/ai — ИИ-ассистент 🤖

<b>Информация</b>
/policy — политика использования
/commands — список команд
/help — справка

<b>Админ</b>
/admin — панель управления 🔧

<i>⭐️ — функции Premium</i>"""


def kb_policy():
    builder = InlineKeyboardBuilder()
    builder.button(text="📖 Команды",  callback_data="menu:commands")
    builder.button(text="◀️ Меню",     callback_data="back:main")
    builder.adjust(2)
    return builder.as_markup()


def kb_commands():
    builder = InlineKeyboardBuilder()
    builder.button(text="📜 Политика", callback_data="menu:policy")
    builder.button(text="◀️ Меню",     callback_data="back:main")
    builder.adjust(2)
    return builder.as_markup()


@router.message(Command("policy"))
async def cmd_policy(message: Message) -> None:
    await message.answer(POLICY_TEXT, reply_markup=kb_policy(), parse_mode="HTML")


@router.callback_query(F.data == "menu:policy")
async def menu_policy(callback: CallbackQuery) -> None:
    await callback.message.edit_text(POLICY_TEXT, reply_markup=kb_policy(), parse_mode="HTML")
    await callback.answer()


@router.message(Command("commands"))
async def cmd_commands(message: Message) -> None:
    await message.answer(COMMANDS_TEXT, reply_markup=kb_commands(), parse_mode="HTML")


@router.callback_query(F.data == "menu:commands")
async def menu_commands(callback: CallbackQuery) -> None:
    await callback.message.edit_text(COMMANDS_TEXT, reply_markup=kb_commands(), parse_mode="HTML")
    await callback.answer()


@router.message(Command("deletedata"))
async def cmd_deletedata(message: Message) -> None:
    builder = InlineKeyboardBuilder()
    builder.button(text="🗑 Удалить все данные", callback_data="confirm_deletedata")
    builder.button(text="❌ Отмена",             callback_data="back:main")
    builder.adjust(1)
    await message.answer(
        "⚠️ <b>Удаление данных</b>\n\n"
        "Это действие удалит <b>все</b> твои данные: привычки, задачи, цели, события, статистику.\n"
        "Отменить невозможно. Ты уверен?",
        reply_markup=builder.as_markup(), parse_mode="HTML"
    )


@router.callback_query(F.data == "confirm_deletedata")
async def confirm_deletedata(callback: CallbackQuery) -> None:
    from sqlalchemy import delete as sql_delete
    from app.database.models import (Achievement, DailyStats, Event, FocusSession,
                                      Goal, Habit, HabitLog, MessageHistory,
                                      Referral, Subtask, Task, User)
    from app.database.session import async_session_factory

    async with async_session_factory() as session:
        from sqlalchemy import select
        user_r = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = user_r.scalar_one_or_none()
        if not user:
            await callback.answer("Пользователь не найден"); return

        uid = user.id
        for model, col in [
            (Achievement, "user_id"), (DailyStats, "user_id"),
            (FocusSession, "user_id"), (MessageHistory, "user_id"),
            (Achievement, "user_id"),
        ]:
            await session.execute(sql_delete(model).where(getattr(model, col) == uid))

        # Subtasks через tasks
        task_ids_r = await session.execute(select(Task.id).where(Task.user_id == uid))
        task_ids = list(task_ids_r.scalars().all())
        if task_ids:
            await session.execute(sql_delete(Subtask).where(Subtask.task_id.in_(task_ids)))

        habit_ids_r = await session.execute(select(Habit.id).where(Habit.user_id == uid))
        habit_ids = list(habit_ids_r.scalars().all())
        if habit_ids:
            await session.execute(sql_delete(HabitLog).where(HabitLog.habit_id.in_(habit_ids)))

        for model in [Task, Event, Goal, Habit, Referral]:
            await session.execute(sql_delete(model).where(model.user_id == uid))

        await session.delete(user)
        await session.commit()

    await callback.message.edit_text(
        "✅ Все данные удалены. Если захочешь вернуться — /start"
    )
    await callback.answer()
    