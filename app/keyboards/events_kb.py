from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from app.database.models import Event


def kb_events_list(events: list[Event]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for e in events:
        date_str = f" · {e.event_date.strftime('%d.%m')}" if e.event_date else ""
        time_str = f" {e.event_time}" if e.event_time else ""
        builder.button(text=f"📅 {e.action}{date_str}{time_str}", callback_data=f"view_event:{e.id}")
    builder.button(text="➕ Добавить событие", callback_data="add_event")
    builder.button(text="◀️ Назад",            callback_data="back:main")
    builder.adjust(1)
    return builder.as_markup()


def kb_event_actions(event_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🗑 Удалить", callback_data=f"delete_event:{event_id}")
    builder.button(text="◀️ Назад",  callback_data="back:events")
    builder.adjust(2)
    return builder.as_markup()


def kb_quick_date() -> InlineKeyboardMarkup:
    """Быстрый выбор даты события."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📅 Сегодня",      callback_data="event_date:today")
    builder.button(text="📅 Завтра",       callback_data="event_date:tomorrow")
    builder.button(text="📅 Через неделю", callback_data="event_date:week")
    builder.button(text="✏️ Ввести дату",  callback_data="event_date:custom")
    builder.button(text="🔁 Повторяющееся", callback_data="event_date:repeat")
    builder.adjust(2, 2, 1)
    return builder.as_markup()


def kb_remind_before() -> InlineKeyboardMarkup:
    """За сколько минут напомнить о событии."""
    builder = InlineKeyboardBuilder()
    builder.button(text="⏰ За 15 мин",  callback_data="remind_before:15")
    builder.button(text="⏰ За 30 мин",  callback_data="remind_before:30")
    builder.button(text="⏰ За 1 час",   callback_data="remind_before:60")
    builder.button(text="⏰ За 1 день",  callback_data="remind_before:1440")
    builder.button(text="⏭ Не напоминать", callback_data="remind_before:0")
    builder.adjust(2, 2, 1)
    return builder.as_markup()


def kb_repeat_frequency() -> InlineKeyboardMarkup:
    """Частота повторения события от выбранной даты."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📅 Каждый день",    callback_data="event_repeat:daily")
    builder.button(text="🔄 Через день",     callback_data="event_repeat:every_other")
    builder.button(text="📆 Раз в неделю",   callback_data="event_repeat:weekly")
    builder.button(text="🗓 Раз в месяц",    callback_data="event_repeat:monthly")
    builder.button(text="🎂 Раз в год",      callback_data="event_repeat:yearly")
    builder.button(text="⏭ Не повторять",    callback_data="event_repeat:none")
    builder.adjust(2, 2, 2)
    return builder.as_markup()