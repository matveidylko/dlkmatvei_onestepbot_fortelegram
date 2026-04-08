from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def kb_main_menu(lang: str = "ru", is_premium: bool = False) -> InlineKeyboardMarkup:
    """
    Главное меню — 3 уровня вложенности вместо 20 кнопок на одном экране.

    Структура:
    ── Ежедневное (самые частые действия — в 1 ряд)
    ── Планирование
    ── Прогресс & ИИ
    ── Ещё (утилиты, скрытые за одной кнопкой)
    """
    b = InlineKeyboardBuilder()

    # ── Блок 1: каждый день ───────────────────────────────────────────────────
    b.button(text="🔥 Привычки",     callback_data="menu:habits")
    b.button(text="✅ Задачи",       callback_data="menu:tasks")
    b.button(text="⏱ Фокус",        callback_data="menu:focus")
    b.button(text="📅 События",      callback_data="menu:events")

    # ── Блок 2: планирование ──────────────────────────────────────────────────
    b.button(text="☀️ Сегодня",      callback_data="menu:today")
    b.button(text="🗓 Неделя",       callback_data="menu:week_plan")
    b.button(text="🎯 Цели",         callback_data="menu:goals")
    b.button(text="🌅 Брифинг",      callback_data="menu:briefing")

    # ── Блок 3: прогресс & ИИ ─────────────────────────────────────────────────
    b.button(text="📊 Стат",   callback_data="menu:stats")
    b.button(text="🏅 Достижения",   callback_data="menu:achievements")
    b.button(text="🤖 ИИ",           callback_data="menu:ai")
    b.button(text="🎲 Вызов",        callback_data="menu:challenge")

    # ── Блок 4: быстрые действия ─────────────────────────────────────────────
    b.button(text="⚡️ Быстро",       callback_data="menu:quick_add")
    b.button(text="🤝 Buddy",        callback_data="menu:buddy")

    # ── Блок 5: утилиты (сжато) ──────────────────────────────────────────────
    premium_text = "⭐️ ✅" if is_premium else "⭐️ Premium"
    b.button(text=premium_text,      callback_data="menu:premium")
    b.button(text="⚙️",              callback_data="menu:settings")
    b.button(text="📤",              callback_data="menu:export")
    b.button(text="👥",              callback_data="menu:ref")

    # 4 | 4 | 4+2=6→4+2 | 2 | 4
    b.adjust(4, 4, 4, 2, 2, 4)
    return b.as_markup()


def kb_back(to: str = "main", label: str = "◀️ Назад") -> InlineKeyboardMarkup:
    """Унифицированная кнопка назад."""
    b = InlineKeyboardBuilder()
    b.button(text=label, callback_data=f"back:{to}")
    return b.as_markup()


def kb_confirm_cancel(confirm_data: str = "confirm", cancel_data: str = "back:main") -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Да",    callback_data=confirm_data)
    b.button(text="❌ Нет",   callback_data=cancel_data)
    b.adjust(2)
    return b.as_markup()