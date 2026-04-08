"""
tutorial.py — Интерактивный туториал для новых пользователей

Запускается после онбординга. 5 шагов, каждый объясняет один раздел.
Пользователь может пропустить в любой момент или перейти к следующему шагу.

Шаги:
  0 — Привычки: как отмечать, стрики, заморозка
  1 — Задачи: приоритеты, дедлайны, подзадачи
  2 — Фокус: таймер, помодоро
  3 — Цели: прогресс, привязка задач
  4 — Итог: что делать каждый день
"""
from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.utils.safe_parse import cb_int

router = Router()

TOTAL_STEPS = 5

STEPS = [
    {
        "title":   "🔥 Привычки — основа всего",
        "text": (
            "Привычки — это ядро OneStep.\n\n"
            "<b>Как работает:</b>\n"
            "• Каждый день заходи и нажимай <b>✅ Выполнено</b>\n"
            "• Растёт счётчик 🔥 — это твоя серия (стрик)\n"
            "• Чем длиннее серия, тем больше XP и выше уровень\n\n"
            "<b>Забыл выполнить?</b>\n"
            "• Используй <b>❄️ Заморозить серию</b> — стрик сохранится\n"
            "• Работает 1 раз в неделю\n\n"
            "<i>Попробуй прямо сейчас: нажми «Привычки» и выполни первую!</i>"
        ),
        "btn": "Привычки →",
        "cb":  "menu:habits",
    },
    {
        "title":   "✅ Задачи — контроль дел",
        "text": (
            "Задачи — для всего что нужно сделать один раз.\n\n"
            "<b>Приоритеты:</b>\n"
            "• 🔴 Высокий — напомню первым\n"
            "• 🟡 Средний — стандартный режим\n"
            "• 🟢 Низкий — когда будет время\n\n"
            "<b>Фишки:</b>\n"
            "• Добавляй подзадачи — разбивай большие дела\n"
            "• Привяжи задачу к цели — прогресс считается сам\n"
            "• Ставь дедлайн — бот напомнит заранее\n\n"
            "<i>Добавь первую задачу на сегодня!</i>"
        ),
        "btn": "Задачи →",
        "cb":  "menu:tasks",
    },
    {
        "title":   "⏱ Фокус — глубокая работа",
        "text": (
            "Фокус-таймер помогает работать без отвлечений.\n\n"
            "<b>Режимы:</b>\n"
            "• ⏱ Обычный — сам выбираешь время\n"
            "• 🍅 Помодоро — 25 мин работа + 5 мин отдых\n\n"
            "<b>Зачем это нужно:</b>\n"
            "• +1 XP за каждые 5 минут фокуса\n"
            "• Статистика показывает сколько часов ты провёл в работе\n"
            "• Можно привязать сессию к конкретной привычке или цели\n\n"
            "<i>25 минут фокуса = 2 часа рассеянной работы по исследованиям.</i>"
        ),
        "btn": "Попробовать фокус →",
        "cb":  "menu:focus",
    },
    {
        "title":   "🎯 Цели — большая картина",
        "text": (
            "Цели — это то ради чего ты делаешь привычки и задачи.\n\n"
            "<b>Типы целей:</b>\n"
            "• 🌍 Глобальная — на месяц и дольше\n"
            "• 📍 Локальная — на неделю или проект\n\n"
            "<b>Как работает прогресс:</b>\n"
            "• Обновляй вручную в % — 25, 50, 75, 100\n"
            "• Привяжи задачи к цели — выполняя их видишь движение\n"
            "• ИИ может разбить цель на конкретные задачи автоматически\n\n"
            "<i>Попробуй добавить одну большую цель на этот месяц!</i>"
        ),
        "btn": "Цели →",
        "cb":  "menu:goals",
    },
    {
        "title":   "🚀 Готово! Твой ежедневный ритм",
        "text": (
            "Ты настроен. Вот идеальный день в OneStep:\n\n"
            "<b>Утро:</b>\n"
            "• Открой <b>☀️ Брифинг</b> — план на день от ИИ\n\n"
            "<b>День:</b>\n"
            "• Выполняй привычки и задачи по мере появления\n"
            "• Используй <b>⏱ Фокус</b> для важных дел\n\n"
            "<b>Вечер:</b>\n"
            "• Получи итог дня в 20:00 — настроение + статистика\n\n"
            "<b>Воскресенье:</b>\n"
            "• Итог недели + новый план от ИИ-коуча\n\n"
            "Удачи! Я рядом 💪"
        ),
        "btn": "В главное меню →",
        "cb":  "back:main",
    },
]


def kb_tutorial(step: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()

    # Кнопка действия (открыть раздел)
    s = STEPS[step]
    if s["cb"] != "back:main":
        b.button(text=s["btn"], callback_data=s["cb"])

    # Навигация
    if step < TOTAL_STEPS - 1:
        b.button(text=f"Далее ({step+2}/{TOTAL_STEPS}) →", callback_data=f"tutorial:{step+1}")
        b.button(text="⏭ Пропустить всё",                   callback_data="tutorial:skip")
        if s["cb"] != "back:main":
            b.adjust(1, 2)
        else:
            b.adjust(2)
    else:
        # Последний шаг
        b.button(text="🚀 Начать!",  callback_data="back:main")
        b.adjust(1)

    return b.as_markup()


def _build_step_text(step: int) -> str:
    s    = STEPS[step]
    pips = ""
    for i in range(TOTAL_STEPS):
        pips += "●" if i == step else "○"
    return (
        f"<b>{s['title']}</b>  <code>{pips}</code>\n\n"
        f"{s['text']}"
    )


async def send_tutorial(message: Message, step: int = 0) -> None:
    """Отправляет первый шаг туториала новым сообщением."""
    await message.answer(
        _build_step_text(step),
        reply_markup=kb_tutorial(step),
        parse_mode="HTML"
    )


@router.callback_query(F.data.startswith("tutorial:"))
async def tutorial_step(callback: CallbackQuery) -> None:
    raw = callback.data.split(":")[1]

    if raw == "skip":
        await callback.message.edit_text(
            "👍 Туториал пропущен.\n\n"
            "Если понадоблется помощь — напиши /help или открой любой раздел меню.",
            reply_markup=_kb_back_main()
        )
        await callback.answer("Пропущено")
        return

    step = cb_int(callback.data, 1)
    if step >= TOTAL_STEPS:
        await callback.message.edit_text(
            "✅ Туториал завершён! Удачи 🚀",
            reply_markup=_kb_back_main()
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        _build_step_text(step),
        reply_markup=kb_tutorial(step),
        parse_mode="HTML"
    )
    await callback.answer()


def _kb_back_main():
    b = InlineKeyboardBuilder()
    b.button(text="◀️ Главное меню", callback_data="back:main")
    return b.as_markup()