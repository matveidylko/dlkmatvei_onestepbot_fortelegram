"""
migrate.py — Авто-миграция для SQLite

Добавляет новые колонки в существующие таблицы.
Вызывается при каждом старте бота — безопасно, пропускает уже существующие колонки.
"""
import logging
import aiosqlite

logger = logging.getLogger(__name__)

# Список миграций: (таблица, колонка, тип_с_дефолтом)
MIGRATIONS = [
    # Goal.progress
    ("goals",   "progress",   "INTEGER DEFAULT 0"),

    # User — геймификация
    ("users",   "xp",         "INTEGER DEFAULT 0"),
    ("users",   "level",      "INTEGER DEFAULT 1"),
    ("users",   "league",     "VARCHAR(16) DEFAULT 'bronze'"),
    ("users",   "season_xp",  "INTEGER DEFAULT 0"),
]


async def run_migrations(db_path: str = "./bot_onestep.db") -> None:
    """
    Добавляет недостающие колонки.
    Новые таблицы (season_challenges, coach_plans) создаются через create_all.
    """
    async with aiosqlite.connect(db_path) as db:
        for table, column, col_def in MIGRATIONS:
            # Проверяем есть ли колонка
            cursor = await db.execute(f"PRAGMA table_info({table})")
            cols   = [row[1] for row in await cursor.fetchall()]

            if column not in cols:
                await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")
                await db.commit()
                logger.info(f"✓ Migration: {table}.{column} добавлена")
            else:
                logger.debug(f"· {table}.{column} уже существует")

    logger.info("Миграции завершены")