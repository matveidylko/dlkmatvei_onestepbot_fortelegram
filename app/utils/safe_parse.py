"""
safe_parse.py — Безопасные утилиты для парсинга данных

Используй вместо int(callback.data.split(":")[1]) — никогда не упадёт.
"""
from typing import Optional


def safe_int(value: str, default: int = 0) -> int:
    """Безопасный int — возвращает default если не число."""
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def split_cb(data: str, index: int, default: str = "") -> str:
    """Безопасный split callback_data по индексу."""
    try:
        return data.split(":")[index]
    except IndexError:
        return default


def cb_int(data: str, index: int, default: int = 0) -> int:
    """Получить int из callback_data по индексу."""
    return safe_int(split_cb(data, index), default)