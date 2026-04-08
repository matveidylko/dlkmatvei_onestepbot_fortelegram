"""
quick_input.py — Парсер быстрого ввода

Примеры:
  «Бег 7:00 каждый пн ср пт»         → создаёт привычку
  «Позвонить маме завтра 15:00 🔴»   → создаёт задачу (высокий приоритет)
  «Встреча с командой пт 14:30»       → создаёт задачу или событие
  «Читать 30мин вечером каждый день» → создаёт привычку

Алгоритм:
1. Ищем ключевые слова повторения → привычка
2. Ищем дату/время → задача с дедлайном
3. Иначе → простая задача без даты
"""
import re
from datetime import date, timedelta
from typing import Optional


DAYS_RU = {
    "пн": "mon", "понедельник": "mon", "пнд": "mon",
    "вт": "tue", "вторник": "tue",
    "ср": "wed", "среда": "wed", "сред": "wed",
    "чт": "thu", "четверг": "thu",
    "пт": "fri", "пятница": "fri", "пятн": "fri",
    "сб": "sat", "суббота": "sat", "субб": "sat",
    "вс": "sun", "воскресенье": "sun", "вск": "sun",
}

RECURRING_KEYWORDS = {
    "каждый день": "daily", "ежедневно": "daily", "каждый":  None,  # проверяем дни
    "каждую неделю": "weekly", "еженедельно": "weekly",
    "каждый месяц": "monthly", "ежемесячно": "monthly",
}

PRIORITY_MAP = {
    "🔴": 1, "❗": 1, "!!": 1, "высокий": 1, "срочно": 1, "важно": 1,
    "🟡": 2, "!": 2,
    "🟢": 3, "низкий": 3,
}

RELATIVE_DATES = {
    "сегодня": 0,
    "завтра": 1,
    "послезавтра": 2,
    "через неделю": 7,
}

WEEKDAY_NAMES = {
    "понедельник": 0, "вторник": 1, "среду": 2, "среда": 2,
    "четверг": 3, "пятницу": 4, "пятница": 4,
    "субботу": 5, "суббота": 5, "воскресенье": 6,
}


def parse_quick_input(text: str) -> dict:
    """
    Парсит строку и возвращает структуру:
    {
        "type": "habit" | "task",
        "action": str,           # название без мета-информации
        "remind_at": str | None, # "HH:MM"
        "due_date": date | None,
        "priority": int,         # 1=high,2=med,3=low
        "recurring": str | None, # "daily"/"weekly"/"monthly"
        "repeat_days": str | None,# "mon,wed,fri"
        "duration_minutes": int | None,
    }
    """
    original = text.strip()
    working  = original.lower()
    result = {
        "type": "task",
        "action": original,
        "remind_at": None,
        "due_date": None,
        "priority": 2,
        "recurring": None,
        "repeat_days": None,
        "duration_minutes": None,
    }

    # ── Приоритет ─────────────────────────────────────────────────────────────
    for marker, p in PRIORITY_MAP.items():
        if marker in original:
            result["priority"] = p
            original = original.replace(marker, "").strip()
            working  = original.lower()
            break

    # ── Время HH:MM ───────────────────────────────────────────────────────────
    time_match = re.search(r"\b(\d{1,2}):(\d{2})\b", working)
    if time_match:
        h, m = int(time_match.group(1)), int(time_match.group(2))
        if 0 <= h <= 23 and 0 <= m <= 59:
            result["remind_at"] = f"{h:02d}:{m:02d}"
            # Убираем время из текста
            original = re.sub(r"\b\d{1,2}:\d{2}\b", "", original).strip()
            working  = original.lower()

    # ── Длительность: «30мин», «30 мин», «1 час» ─────────────────────────────
    dur_match = re.search(r"(\d+)\s*(мин|минут|час|ч)\b", working)
    if dur_match:
        n, unit = int(dur_match.group(1)), dur_match.group(2)
        result["duration_minutes"] = n * 60 if unit in ("час", "ч") else n
        original = re.sub(r"\d+\s*(мин|минут|час|ч)\b", "", original, flags=re.IGNORECASE).strip()
        working  = original.lower()

    # ── Повторяющиеся дни: «каждый пн ср пт» ─────────────────────────────────
    day_tokens = []
    for ru, eng in DAYS_RU.items():
        if re.search(r"\b" + re.escape(ru) + r"\b", working):
            if eng not in day_tokens:
                day_tokens.append(eng)
            original = re.sub(r"\b" + re.escape(ru) + r"\b", "", original, flags=re.IGNORECASE).strip()
            working  = original.lower()

    if day_tokens:
        result["repeat_days"] = ",".join(day_tokens)
        result["type"] = "habit"
        result["recurring"] = "weekly"  # по дням = еженедельный паттерн

    # ── Ключевые слова повторения ─────────────────────────────────────────────
    for kw, rec in RECURRING_KEYWORDS.items():
        if kw in working:
            if rec:
                result["recurring"] = rec
                result["type"] = "habit"
            original = original.replace(kw, "").strip()
            working  = original.lower()
            break

    # ── Относительные даты ────────────────────────────────────────────────────
    if result["type"] == "task":
        for phrase, delta in RELATIVE_DATES.items():
            if phrase in working:
                result["due_date"] = date.today() + timedelta(days=delta)
                original = original.replace(phrase, "").strip()
                working  = original.lower()
                break

        # «В пятницу», «в понедельник» → ближайший такой день
        if not result["due_date"]:
            for day_name, weekday in WEEKDAY_NAMES.items():
                if re.search(r"\bв\s+" + re.escape(day_name) + r"\b", working):
                    today_wd = date.today().weekday()
                    delta    = (weekday - today_wd) % 7 or 7
                    result["due_date"] = date.today() + timedelta(days=delta)
                    original = re.sub(r"\bв\s+" + re.escape(day_name) + r"\b", "",
                                      original, flags=re.IGNORECASE).strip()
                    working  = original.lower()
                    break

    # ── Убираем слова «каждый», «в» в начале ─────────────────────────────────
    original = re.sub(r"^(каждый|каждую|каждое|в)\s+", "", original.strip(), flags=re.IGNORECASE)
    original = re.sub(r"\s+", " ", original).strip(" ,.-")

    if original:
        result["action"] = original

    return result


def describe_parsed(p: dict) -> str:
    """Человекочитаемое описание что распарсилось — для подтверждения."""
    t = "🔥 Привычка" if p["type"] == "habit" else "✅ Задача"
    lines = [f"{t}: <b>{p['action']}</b>"]

    if p["remind_at"]:
        lines.append(f"⏰ {p['remind_at']}")
    if p["due_date"]:
        lines.append(f"📅 {p['due_date'].strftime('%d.%m.%Y')}")
    if p["repeat_days"]:
        days_ru = {"mon":"Пн","tue":"Вт","wed":"Ср","thu":"Чт","fri":"Пт","sat":"Сб","sun":"Вс"}
        days_str = " ".join(days_ru.get(d, d) for d in p["repeat_days"].split(","))
        lines.append(f"📅 Дни: {days_str}")
    elif p["recurring"]:
        labels = {"daily": "каждый день", "weekly": "каждую неделю", "monthly": "каждый месяц"}
        lines.append(f"🔁 {labels.get(p['recurring'], p['recurring'])}")
    if p["duration_minutes"]:
        lines.append(f"⏱ {p['duration_minutes']} мин")
    pmap = {1: "🔴 Высокий", 2: "🟡 Средний", 3: "🟢 Низкий"}
    if p["type"] == "task":
        lines.append(f"📌 Приоритет: {pmap.get(p['priority'], '—')}")

    return "\n".join(lines)