"""
i18n.py — Интернационализация (RU / BY / EN)
Использование: t("key", lang=user.language)
"""

TEXTS: dict[str, dict[str, str]] = {
    # Главное меню
    "main_menu": {
        "ru": "Главное меню:",
        "by": "Галоўнае меню:",
        "en": "Main menu:",
    },
    # Привет в диалоге
    "ai_greeting": {
        "ru": "🤖 *ИИ-ассистент OneStep*\n\nПривет, {name}! Я знаю твои цели, привычки и прогресс.\nСпроси меня что угодно!\n\n_Напиши сообщение или выбери действие:_",
        "by": "🤖 *ІІ-асістэнт OneStep*\n\nПрывіт, {name}! Я ведаю твае мэты і звычкі.\nСпытай мяне пра што заўгодна!\n\n_Напіш паведамленне або выбяры дзеянне:_",
        "en": "🤖 *OneStep AI Assistant*\n\nHi, {name}! I know your goals, habits and progress.\nAsk me anything!\n\n_Write a message or choose an action:_",
    },
    # Кнопки диалога
    "btn_analyze":   {"ru": "📊 Анализ прогресса", "by": "📊 Аналіз прагрэсу", "en": "📊 Progress analysis"},
    "btn_exit_chat": {"ru": "🚪 Выйти из чата",    "by": "🚪 Выйсці з чата",   "en": "🚪 Exit chat"},
    # Кнопки меню
    "btn_goals":     {"ru": "🎯 Цели",          "by": "🎯 Мэты",         "en": "🎯 Goals"},
    "btn_habits":    {"ru": "🔥 Привычки",      "by": "🔥 Звычкі",       "en": "🔥 Habits"},
    "btn_tasks":     {"ru": "✅ Задачи",        "by": "✅ Заданні",      "en": "✅ Tasks"},
    "btn_events":    {"ru": "📅 События",       "by": "📅 Падзеі",       "en": "📅 Events"},
    "btn_focus":     {"ru": "⏱ Фокус",         "by": "⏱ Фокус",        "en": "⏱ Focus"},
    "btn_stats":     {"ru": "📊 Статистика",    "by": "📊 Статыстыка",   "en": "📊 Statistics"},
    "btn_ai":        {"ru": "🤖 ИИ-ассистент",  "by": "🤖 ІІ-асістэнт",  "en": "🤖 AI Assistant"},
    "btn_today":     {"ru": "📅 План на день",  "by": "📅 План на дзень","en": "📅 Day plan"},
    "btn_briefing":  {"ru": "☀️ Брифинг",       "by": "☀️ Брыфінг",      "en": "☀️ Briefing"},
    "btn_achieve":   {"ru": "🏅 Достижения",    "by": "🏅 Дасягненні",   "en": "🏅 Achievements"},
    "btn_archive":   {"ru": "📦 Архив",         "by": "📦 Архіў",        "en": "📦 Archive"},
    "btn_settings":  {"ru": "⚙️ Настройки",     "by": "⚙️ Налады",       "en": "⚙️ Settings"},
    "btn_export":    {"ru": "📤 Экспорт",       "by": "📤 Экспарт",      "en": "📤 Export"},
    "btn_ref":       {"ru": "👥 Рефералы",      "by": "👥 Рэфералы",     "en": "👥 Referrals"},
    # Выбор языка
    "choose_lang":   {"ru": "🌍 Выбери язык:",  "by": "🌍 Выбяры мову:", "en": "🌍 Choose language:"},
    "lang_saved":    {"ru": "✅ Язык изменён!",  "by": "✅ Мова зменена!","en": "✅ Language changed!"},
    # Онбординг
    "ob_welcome": {
        "ru": "👋 Привет! Я <b>OneStep</b> — твой личный помощник.\n\nПомогу выстроить привычки, достичь целей и стать лучше каждый день.\n\n<b>Зачем ты здесь?</b>",
        "by": "👋 Прывіт! Я <b>OneStep</b> — твой асабісты памочнік.\n\nДапамагу выбудаваць звычкі і дасягнуць мэт.\n\n<b>Навошта ты тут?</b>",
        "en": "👋 Hi! I'm <b>OneStep</b> — your personal assistant.\n\nI'll help you build habits, achieve goals and grow every day.\n\n<b>What brings you here?</b>",
    },
    # Статусы
    "back":       {"ru": "◀️ Назад",   "by": "◀️ Назад",  "en": "◀️ Back"},
    "cancel":     {"ru": "❌ Отмена",  "by": "❌ Адмена", "en": "❌ Cancel"},
    "confirm":    {"ru": "✅ Готово",  "by": "✅ Гатова", "en": "✅ Done"},
    # Фото → задачи
    "photo_analyzing": {
        "ru": "🔍 Анализирую изображение...",
        "by": "🔍 Аналізую выяву...",
        "en": "🔍 Analyzing image...",
    },
    "photo_result": {
        "ru": "📋 <b>Из фото извлечены задачи:</b>",
        "by": "📋 <b>З фота здабытыя заданні:</b>",
        "en": "📋 <b>Tasks extracted from photo:</b>",
    },
    "photo_premium": {
        "ru": "⭐️ <b>Фото → задачи — функция Premium.</b>",
        "by": "⭐️ <b>Фота → заданні — функцыя Premium.</b>",
        "en": "⭐️ <b>Photo → tasks is a Premium feature.</b>",
    },
}


def t(key: str, lang: str = "ru", **kwargs) -> str:
    """Получить перевод по ключу. kwargs — форматирование (напр. name=user.name)."""
    lang = lang if lang in ("ru", "by", "en") else "ru"
    text = TEXTS.get(key, {}).get(lang) or TEXTS.get(key, {}).get("ru") or key
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, IndexError):
            pass
    return text