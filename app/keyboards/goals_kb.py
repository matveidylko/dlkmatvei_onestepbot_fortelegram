from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from app.database.models import Goal


def kb_goal_type() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🌍 Глобальная",  callback_data="goal_type:global_")
    builder.button(text="📍 Локальная",   callback_data="goal_type:local")
    builder.adjust(2)
    return builder.as_markup()


def kb_goals_list(goals: list[Goal], action: str = "view") -> InlineKeyboardMarkup:
    """Список целей — для просмотра или выбора."""
    builder = InlineKeyboardBuilder()
    for goal in goals:
        icon = "🌍" if (goal.type.value if hasattr(goal.type, "value") else goal.type) == "global" else "📍"
        done_icon = "✅ " if goal.is_achieved else ""
        pct   = getattr(goal, "progress", None) or 0
        pct_s = f" {pct}%" if pct > 0 and not goal.is_achieved else ""
        builder.button(
            text=f"{done_icon}{icon} {goal.title}{pct_s}",
            callback_data=f"{action}_goal:{goal.id}"
        )
    builder.button(text="🔍",          callback_data="open_filter:goals")
    builder.button(text="➕ Цель",    callback_data="add_goal")
    builder.button(text="◀️",         callback_data="back:main")
    n = len(goals)
    builder.adjust(*([1] * n), 3)
    return builder.as_markup()


def kb_goal_actions(goal_id: int, is_achieved: bool = False, progress: int = 0) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    if not is_achieved:
        pct_lbl = f" {progress}%" if progress > 0 else ""
        b.button(text=f"📊 Прогресс{pct_lbl}", callback_data=f"goal_progress:{goal_id}")
        b.button(text="✅ Достигнута",          callback_data=f"achieve_goal:{goal_id}")
    b.button(text="🤖 → Задачи",               callback_data=f"ai_breakdown:{goal_id}")
    b.button(text="✏️",                        callback_data=f"edit_goal:{goal_id}")
    b.button(text="🏷",                        callback_data=f"manage_tags:goal:{goal_id}")
    b.button(text="🗑",                        callback_data=f"delete_goal:{goal_id}")
    b.button(text="◀️",                        callback_data="back:goals")
    if not is_achieved:
        b.adjust(2, 1, 3, 1)
    else:
        b.adjust(1, 3, 1)
    return b.as_markup()



PRESET_TAGS_GOALS = ["💼 работа", "📚 учёба", "💪 здоровье", "🏠 дом", "💰 финансы", "🌱 рост", "🎯 приоритет", "🔥 срочно"]


def kb_goal_tags(selected: list[str]) -> InlineKeyboardMarkup:
    """Выбор тегов при создании цели."""
    builder = InlineKeyboardBuilder()
    for tag in PRESET_TAGS_GOALS:
        check = "✅ " if tag in selected else ""
        builder.button(text=f"{check}{tag}", callback_data=f"gtag_toggle:{tag}")
    builder.button(text="✏️ Свой тег",     callback_data="gtag_custom")
    builder.button(text="⏭ Пропустить",    callback_data="gtag_skip")
    builder.button(text="✅ Готово",        callback_data="gtag_done")
    builder.adjust(2, 2, 2, 2, 1, 2)
    return builder.as_markup()

def kb_skip_deadline() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="⏭ Без дедлайна", callback_data="skip_deadline")
    return builder.as_markup()