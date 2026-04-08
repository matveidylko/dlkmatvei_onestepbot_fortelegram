from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from app.database.models import Habit

DAYS_RU = {
    "mon": "Пн", "tue": "Вт", "wed": "Ср",
    "thu": "Чт", "fri": "Пт", "sat": "Сб", "sun": "Вс"
}

WEEKDAYS    = ["mon", "tue", "wed", "thu", "fri"]
ALL_DAYS    = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
EVERY_OTHER = ["mon", "wed", "fri", "sun"]


def kb_habits_list(habits: list[Habit]) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for h in habits:
        # Индикатор стрика — огонь только от 3+
        if h.streak_current >= 30:   streak = " 👑"
        elif h.streak_current >= 14: streak = f" 🔥{h.streak_current}"
        elif h.streak_current >= 3:  streak = f" 🔥{h.streak_current}"
        elif h.streak_current > 0:   streak = f" ·{h.streak_current}"
        else:                         streak = ""
        # Обрезаем длинные названия
        name = h.action[:30] + "…" if len(h.action) > 30 else h.action
        b.button(text=f"{name}{streak}", callback_data=f"view_habit:{h.id}")
    # Нижние кнопки — короче
    b.button(text="🔍",              callback_data="open_filter:habits")
    b.button(text="📦 Архив",        callback_data="menu:habit_archive")
    b.button(text="➕ Привычка",     callback_data="add_habit")
    b.button(text="◀️",              callback_data="back:main")
    b.adjust(*([1] * len(habits)), 4)
    return b.as_markup()


def kb_repeat_days(selected: list[str] = None) -> InlineKeyboardMarkup:
    """Выбор дней с чекбоксами + быстрые пресеты."""
    selected = selected or []
    b = InlineKeyboardBuilder()
    for code, label in DAYS_RU.items():
        check = "✅" if code in selected else "·"
        b.button(text=f"{check} {label}", callback_data=f"day:{code}")
    b.adjust(4, 3)
    b.button(text="Будни",       callback_data="days_preset:weekdays")
    b.button(text="Каждый день", callback_data="days_preset:all")
    b.button(text="Ч/Д",         callback_data="days_preset:other")
    b.adjust(4, 3, 3)
    b.button(text="✓ Готово", callback_data="days_done")
    b.adjust(4, 3, 3, 1)
    return b.as_markup()


def kb_habit_actions(habit_id: int, streak: int = 0, freeze_used: bool = False) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(text="✅ Выполнено",    callback_data=f"done_habit:{habit_id}")
    b.button(text="⏱ Фокус",        callback_data=f"focus_habit:{habit_id}")
    if streak > 0 and not freeze_used:
        b.button(text="❄️ Заморозить", callback_data=f"freeze_habit:{habit_id}")
    b.button(text="✏️",              callback_data=f"edit_habit:{habit_id}")
    b.button(text="🏷",              callback_data=f"manage_tags:habit:{habit_id}")
    b.button(text="🗑",              callback_data=f"delete_habit:{habit_id}")
    b.button(text="◀️",              callback_data="back:habits")
    if streak > 0 and not freeze_used:
        b.adjust(2, 1, 3, 1)
    else:
        b.adjust(2, 3, 1)
    return b.as_markup()