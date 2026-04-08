"""
onboarding_suggestions.py — Умные предложения привычек при онбординге
Предлагает готовые привычки исходя из цели и стиля пользователя
"""

HABIT_SUGGESTIONS: dict[str, list[dict]] = {
    "study": [
        {"action": "Читать 20 минут", "remind_at": "08:00", "repeat": "mon,tue,wed,thu,fri"},
        {"action": "Повторять конспекты", "remind_at": "19:00", "repeat": "mon,tue,wed,thu,fri"},
        {"action": "Решать задачи / практиковаться", "remind_at": "10:00", "repeat": "mon,tue,wed,thu,fri,sat"},
        {"action": "Делать заметки в течение дня", "remind_at": "21:00", "repeat": "mon,tue,wed,thu,fri"},
    ],
    "work": [
        {"action": "Планировать день с утра", "remind_at": "08:30", "repeat": "mon,tue,wed,thu,fri"},
        {"action": "Глубокая работа без отвлечений (1ч)", "remind_at": "10:00", "repeat": "mon,tue,wed,thu,fri"},
        {"action": "Ревью задач вечером", "remind_at": "18:00", "repeat": "mon,tue,wed,thu,fri"},
        {"action": "Отвечать на письма блоками", "remind_at": "12:00", "repeat": "mon,tue,wed,thu,fri"},
    ],
    "self_dev": [
        {"action": "Медитация 10 минут", "remind_at": "07:00", "repeat": "mon,tue,wed,thu,fri,sat,sun"},
        {"action": "Физическая активность", "remind_at": "07:30", "repeat": "mon,wed,fri"},
        {"action": "Читать книгу 15 минут", "remind_at": "21:30", "repeat": "mon,tue,wed,thu,fri,sat,sun"},
        {"action": "Дневник — 3 вещи за которые благодарен", "remind_at": "22:00", "repeat": "mon,tue,wed,thu,fri,sat,sun"},
    ],
    "chaos": [
        {"action": "Уборка 10 минут", "remind_at": "20:00", "repeat": "mon,tue,wed,thu,fri"},
        {"action": "Составить список задач на завтра", "remind_at": "22:00", "repeat": "mon,tue,wed,thu,fri,sat,sun"},
        {"action": "Разобрать входящие сообщения", "remind_at": "09:00", "repeat": "mon,tue,wed,thu,fri"},
        {"action": "Спать вовремя", "remind_at": "23:00", "repeat": "mon,tue,wed,thu,fri,sat,sun"},
    ],
    "other": [
        {"action": "Утренняя зарядка", "remind_at": "07:30", "repeat": "mon,tue,wed,thu,fri,sat,sun"},
        {"action": "Пить воду 8 стаканов", "remind_at": "09:00", "repeat": "mon,tue,wed,thu,fri,sat,sun"},
        {"action": "Прогулка на свежем воздухе", "remind_at": "18:30", "repeat": "mon,tue,wed,thu,fri,sat,sun"},
        {"action": "Без телефона 1 час перед сном", "remind_at": "22:00", "repeat": "mon,tue,wed,thu,fri,sat,sun"},
    ],
}


def get_suggestions(purpose: str) -> list[dict]:
    return HABIT_SUGGESTIONS.get(purpose, HABIT_SUGGESTIONS["other"])