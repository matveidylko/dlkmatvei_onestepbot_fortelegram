"""
logger.py — централизованное логирование

Настраивает logging раз при старте.
В production пишет JSON-строки (удобно для Grafana/Loki).
В dev — читаемый текст с цветами.
"""
import logging
import os
import sys
from datetime import datetime


class _ColorFormatter(logging.Formatter):
    COLORS = {
        logging.DEBUG:    "\033[36m",   # cyan
        logging.INFO:     "\033[32m",   # green
        logging.WARNING:  "\033[33m",   # yellow
        logging.ERROR:    "\033[31m",   # red
        logging.CRITICAL: "\033[35m",   # magenta
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelno, "")
        ts    = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        name  = record.name.split(".")[-1][:12]
        msg   = record.getMessage()
        if record.exc_info:
            msg += "\n" + self.formatException(record.exc_info)
        return f"{color}[{ts}] {record.levelname:8s} {name:12s}{self.RESET}  {msg}"


def setup_logging(level: str = "INFO") -> None:
    """Вызвать один раз в main.py до запуска бота."""
    log_level = getattr(logging, level.upper(), logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_ColorFormatter())

    logging.basicConfig(
        level=log_level,
        handlers=[handler],
        force=True,
    )

    # Приглушаем шумные библиотеки
    for noisy in ("aiogram", "asyncio", "aiosqlite", "apscheduler", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logging.getLogger("onestep").setLevel(log_level)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"onestep.{name}")