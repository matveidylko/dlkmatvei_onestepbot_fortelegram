from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from app.database.models import Task


def kb_tasks_list(tasks: list[Task]) -> InlineKeyboardMarkup:
    from datetime import date as _d
    today = _d.today()
    b = InlineKeyboardBuilder()
    for t in tasks:
        if t.is_done:
            prefix = "✅"
        elif t.due_date and t.due_date < today:
            prefix = "🚨"
        elif t.due_date and t.due_date == today:
            prefix = "⚡️"
        else:
            pmap = {1: "🔴", 2: "🟡", 3: "🟢"}
            prefix = pmap.get(t.priority, "⬜")
        date_str = f" {t.due_date.strftime('%d.%m')}" if t.due_date else ""
        name = t.action[:28] + "…" if len(t.action) > 28 else t.action
        b.button(text=f"{prefix} {name}{date_str}", callback_data=f"view_task:{t.id}")
    # Нижние — иконки без лишних слов
    b.button(text="🔍",          callback_data="open_filter:tasks")
    b.button(text="➕ Задача",   callback_data="add_task")
    b.button(text="◀️",          callback_data="back:main")
    b.adjust(*([1] * len(tasks)), 3)
    return b.as_markup()


def kb_task_actions(task_id: int, is_done: bool, subtasks: list = None) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    if subtasks:
        for s in subtasks[:6]:
            icon = "✅" if s.is_done else "⬜"
            b.button(
                text=f"{icon} {s.action[:32]}",
                callback_data=f"toggle_subtask:{s.id}:{task_id}"
            )
    if not is_done:
        b.button(text="✅ Готово",   callback_data=f"done_task:{task_id}")
    b.button(text="➕ Шаг",         callback_data=f"add_subtask:{task_id}")
    b.button(text="✏️",             callback_data=f"edit_task:{task_id}")
    b.button(text="🏷",             callback_data=f"manage_tags:task:{task_id}")
    b.button(text="🗑",             callback_data=f"delete_task:{task_id}")
    b.button(text="◀️",             callback_data="back:tasks")
    n_subs = len(subtasks) if subtasks else 0
    if n_subs > 0:
        b.adjust(*([1] * min(n_subs, 6)), 2, 3, 1)
    else:
        b.adjust(2, 3, 1)
    return b.as_markup()


def kb_choose_goal(goals: list, skip: bool = True) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    for g in goals:
        title = g.title[:30] + "…" if len(g.title) > 30 else g.title
        b.button(text=f"🎯 {title}", callback_data=f"task_goal:{g.id}")
    if skip:
        b.button(text="⏭ Без цели", callback_data="task_goal:none")
    b.adjust(1)
    return b.as_markup()


def kb_quick_date() -> InlineKeyboardMarkup:
    """Быстрый выбор даты — компактно."""
    b = InlineKeyboardBuilder()
    b.button(text="Сегодня",    callback_data="task_date:today")
    b.button(text="Завтра",     callback_data="task_date:tomorrow")
    b.button(text="Неделя",     callback_data="task_date:week")
    b.button(text="📅 Дата…",   callback_data="task_date:custom")
    b.button(text="Без даты",   callback_data="task_date:none")
    b.adjust(3, 2)
    return b.as_markup()