"""
parsers.py — Гибкий парсинг дат и времени

Форматы времени:  9:00 / 09:00 / 9.00 / 9-00 / 900 / 9
Форматы дат:      01.03.2026 / 01.03.26 / 01/03/26 / 01-03-26 / 01\03\26 / 2026-03-01
Быстрые слова:    сегодня / завтра / послезавтра / через неделю / через месяц
"""
import re
from datetime import date, timedelta
from typing import Optional


# ─── Парсинг времени ──────────────────────────────────────────────────────────

def parse_time(text: str) -> Optional[str]:
    """Возвращает 'HH:MM', '' (без напоминания) или None (ошибка)."""
    text = text.strip().lower()

    if text in ("-", "нет", "без", "пропустить", "skip"):
        return ""

    # 9:00 / 09:00 / 9.00 / 9-00 / 9 00
    match = re.match(r'^(\d{1,2})[:\.\- ](\d{2})$', text)
    if match:
        h, m = int(match.group(1)), int(match.group(2))
        if 0 <= h <= 23 and 0 <= m <= 59:
            return f"{h:02d}:{m:02d}"

    # 900 = 9:00 / 1430 = 14:30
    match = re.match(r'^(\d{3,4})$', text)
    if match:
        raw = match.group(1)
        h, m = (int(raw[0]), int(raw[1:])) if len(raw) == 3 else (int(raw[:2]), int(raw[2:]))
        if 0 <= h <= 23 and 0 <= m <= 59:
            return f"{h:02d}:{m:02d}"

    # Только час: 9 → 09:00
    match = re.match(r'^(\d{1,2})$', text)
    if match:
        h = int(match.group(1))
        if 0 <= h <= 23:
            return f"{h:02d}:00"

    return None


def parse_time_or_error(text: str) -> tuple[Optional[str], Optional[str]]:
    """Возвращает (time_str, error_msg). time_str=None означает без напоминания."""
    result = parse_time(text)
    if result is None:
        return None, (
            "❌ Не понял формат времени.\n"
            "Попробуй: <code>9:00</code> / <code>9.00</code> / <code>900</code> / <code>21</code>\n"
            "Или «-» если напоминание не нужно"
        )
    return result or None, None


# ─── Парсинг дат ──────────────────────────────────────────────────────────────

def parse_date(text: str) -> Optional[date]:
    """Возвращает date или None."""
    text = text.strip().lower()
    today = date.today()

    quick = {
        "сегодня":      today,
        "today":        today,
        "завтра":       today + timedelta(days=1),
        "tomorrow":     today + timedelta(days=1),
        "послезавтра":  today + timedelta(days=2),
        "через неделю": today + timedelta(weeks=1),
        "через месяц":  today + timedelta(days=30),
    }
    if text in quick:
        return quick[text]

    # Нормализуем разделители → точка
    normalized = re.sub(r'[/\\\-]', '.', text)
    parts = normalized.split('.')

    if len(parts) != 3:
        return None

    try:
        # ISO: 2026.03.01
        if len(parts[0]) == 4:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))

        # Стандарт: день.месяц.год (двух- или четырёхзначный)
        d, m = int(parts[0]), int(parts[1])
        y = 2000 + int(parts[2]) if len(parts[2]) == 2 else int(parts[2])
        return date(y, m, d)
    except ValueError:
        return None


def parse_date_or_error(text: str) -> tuple[Optional[date], Optional[str]]:
    """Возвращает (date_obj, error_msg)."""
    result = parse_date(text)
    if result is None:
        return None, (
            "❌ Не понял формат даты.\n"
            "Попробуй: <code>01.03.2026</code> / <code>1.3.26</code> / <code>01/03/26</code>\n"
            "Или: <code>сегодня</code> / <code>завтра</code> / <code>через неделю</code>"
        )
    if result < date.today():
        return None, "❌ Дата уже прошла. Укажи будущую дату."
    return result, None