"""
smart_push.py — Умные пуши 3.0

Персонализированное расписание уведомлений под архетип пользователя.
Жаворонок получает брифинг в 7:00, Сова — в 10:00.
Напоминания о привычках тоже сдвигаются под пик активности.
"""

# Расписание по архетипам (час дня)
ARCHETYPE_SCHEDULE = {
    "lark": {
        "morning_brief":    7,   # брифинг
        "habit_reminder":   8,   # первые привычки
        "focus_suggest":    9,   # предложить фокус
        "evening_checkin": 19,   # вечерний чекин
        "daily_report":    20,   # итог дня
    },
    "owl": {
        "morning_brief":   10,
        "habit_reminder":  11,
        "focus_suggest":   20,
        "evening_checkin": 21,
        "daily_report":    22,
    },
    "sprinter": {
        "morning_brief":    8,
        "habit_reminder":   9,
        "focus_suggest":   14,   # после обеда — энергия для спринта
        "evening_checkin": 19,
        "daily_report":    20,
    },
    "marathon": {
        "morning_brief":    8,
        "habit_reminder":   9,
        "focus_suggest":   10,
        "evening_checkin": 20,
        "daily_report":    21,
    },
    "chaotic": {
        "morning_brief":    9,   # чуть позже — мягче
        "habit_reminder":  10,
        "focus_suggest":   15,
        "evening_checkin": 20,
        "daily_report":    21,
    },
    "default": {
        "morning_brief":    8,
        "habit_reminder":   9,
        "focus_suggest":   14,
        "evening_checkin": 20,
        "daily_report":    21,
    },
}

# Персонализированные тексты пушей по архетипу
PUSH_TEXTS = {
    "lark": {
        "morning":  "🌅 Доброе утро, Жаворонок! Твой пик — прямо сейчас. Что делаем сегодня?",
        "habit":    "⏰ Самое продуктивное время! Выполни привычки пока есть энергия.",
        "evening":  "🌇 Вечер — время подвести итоги. Как прошёл день?",
        "miss":     "😴 Уже вечер, а ты ещё не отметил привычки. Не теряй серию!",
    },
    "owl": {
        "morning":  "🦉 Привет, Сова! Не спеши — твоё время ещё впереди.",
        "habit":    "🌙 Вечер — твой пик! Самое время для важных привычек.",
        "evening":  "🦉 Сова в своей стихии. Как идут дела?",
        "miss":     "🦉 Ещё не поздно — выполни привычки до полуночи!",
    },
    "sprinter": {
        "morning":  "⚡️ Спринтер, готовься к рывку! Сегодня твой день?",
        "habit":    "⚡️ Врываемся! 5 минут на привычки — и снова в бой.",
        "evening":  "⚡️ Как спринт сегодня? Подведём итоги.",
        "miss":     "⚡️ Даже спринтеры делают каждый шаг. Отметь привычки!",
    },
    "marathon": {
        "morning":  "🏃 Марафонец, ещё один день дистанции. Держим темп!",
        "habit":    "🏃 Стабильность — твоя сила. Ещё один шаг вперёд.",
        "evening":  "🏃 Финишная прямая дня. Всё по плану?",
        "miss":     "🏃 Марафон требует каждого шага. Не пропускай!",
    },
    "chaotic": {
        "morning":  "🌪 Доброе утро! Сегодня — один маленький шаг. Просто один.",
        "habit":    "🌪 Хаос управляем! Выполни хотя бы одну привычку.",
        "evening":  "🌪 Как прошёл день? Даже маленький прогресс — это прогресс.",
        "miss":     "🌪 Стрик ждёт тебя! Ещё не поздно.",
    },
    "default": {
        "morning":  "☀️ Доброе утро! Как планируешь день?",
        "habit":    "🔔 Время для привычек!",
        "evening":  "🌙 Как прошёл день?",
        "miss":     "⚠️ Не забудь отметить привычки!",
    },
}


def get_schedule(archetype: str) -> dict:
    """Возвращает расписание пушей для архетипа."""
    return ARCHETYPE_SCHEDULE.get(archetype or "default", ARCHETYPE_SCHEDULE["default"])


def get_push_text(archetype: str, push_type: str) -> str:
    """Возвращает персонализированный текст пуша."""
    texts = PUSH_TEXTS.get(archetype or "default", PUSH_TEXTS["default"])
    return texts.get(push_type, PUSH_TEXTS["default"].get(push_type, ""))


def get_optimal_reminder_hour(archetype: str, default_hour: int = 9) -> int:
    """
    Возвращает оптимальный час напоминания для привычки.
    Если архетип известен — корректирует под пик активности.
    """
    schedule = get_schedule(archetype)
    return schedule.get("habit_reminder", default_hour)


async def apply_archetype_schedule(bot, user, scheduler) -> None:
    """
    Пересчитывает время всех системных джобов под архетип пользователя.
    Вызывается после вычисления ДНК.
    """
    if not user.archetype:
        return

    schedule = get_schedule(user.archetype)
    tz_offset = _parse_tz(user.timezone or "utc3")

    # Пересчитываем время брифинга
    brief_hour = (schedule["morning_brief"] - tz_offset) % 24
    # Обновляем custom_morning_time
    from sqlalchemy import update
    from app.database.models import User as UserModel
    from app.database.session import async_session_factory

    async with async_session_factory() as session:
        u = await session.get(UserModel, user.id)
        if u and not u.custom_morning_time:
            u.custom_morning_time = f"{schedule['morning_brief']:02d}:00"
            await session.commit()


def _parse_tz(tz_str: str) -> int:
    """utc3 → 3, utc-5 → -5, utc0 → 0"""
    try:
        s = tz_str.lower().replace("utc", "").replace("+", "")
        return int(s)
    except ValueError:
        return 3