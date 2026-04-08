<div align="center">

# 🚀 OneStep Bot

**Telegram-бот нового поколения для трекинга привычек, целей и задач с поддержкой ИИ**

[![Python](https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white)](https://python.org)
[![aiogram](https://img.shields.io/badge/aiogram-3.7-green?logo=telegram)](https://aiogram.dev)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-red)](https://sqlalchemy.org)
[![License](https://img.shields.io/badge/license-MIT-orange)](LICENSE)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)](Dockerfile)

</div>

---

## 📋 Содержание

- [О проекте](#-о-проекте)
- [Возможности](#-возможности)
- [Стек технологий](#-стек-технологий)
- [Структура проекта](#-структура-проекта)
- [Быстрый старт](#-быстрый-старт)
- [Переменные окружения](#-переменные-окружения)
- [Docker-деплой](#-docker-деплой)
- [База данных](#-база-данных)
- [ИИ-возможности](#-ии-возможности)
- [Монетизация](#-монетизация)
- [Безопасность](#-безопасность)

---

## 💡 О проекте

OneStep — это полнофункциональный Telegram-бот для управления личной продуктивностью. Проект объединяет трекинг привычек, задач и целей с геймификацией, социальными функциями и встроенным ИИ-ассистентом на базе Groq API (Llama 3.3 70B).

**Масштаб:** 102 Python-файла, ~20 000 строк кода, 23 модели базы данных, 35 роутеров, 13 cron-задач.

---

## ✨ Возможности

### 📋 Продуктивность
- **Привычки** — ежедневное отслеживание с системой стриков и заморозкой
- **Задачи** — подзадачи, теги, фильтры, приоритеты
- **Цели** — глобальные и локальные с ИИ-разбивкой на шаги
- **События** — повторяющиеся напоминания в нужное время
- **Фокус-таймер** — сессии без прерываний с подсчётом времени
- **Быстрый ввод** — добавление через единую строку

### 🤖 ИИ (Groq API, Llama 3.3 70B)
- **Утренний брифинг** — персональный план дня
- **ИИ-коуч** — еженедельный разбор прогресса
- **Диалог с памятью** — контекстный чат по вашим данным
- **ДНК продуктивности** — анализ архетипа (жаворонок/сова/спринтер/марафонец)
- **Анти-прокрастинация** — разбор задач на микрошаги

### 🎮 Геймификация
- 51+ уровень, система XP, сезонные лиги
- 50+ достижений с анимацией разблокировки
- Публичные и личные челленджи
- Ежедневные случайные задания
- **Ставки на привычки** — проигрыш → автодонат в благотворительность

### 👥 Социальность
- **Buddy-система** — парный трекинг с напарником
- Публичные профили с рейтингами
- Лидерборды по лигам

### 🧊 Защита стрика
- **Щит стрика** — купить за XP или Telegram Stars (3/7 дней)
- Заморозка — раз в неделю бесплатно

### 📊 Аналитика
- Детальная статистика по всем категориям
- **Тепловая карта года** — как GitHub, но для привычек
- **Призрак прошлого** — сравнение с собой месяц назад

### 📤 Экспорт данных
- CSV, iCal, Notion Markdown, ZIP-архив всех данных

---

## 🛠 Стек технологий

| Компонент | Технология |
|-----------|------------|
| Bot Framework | aiogram 3.7 |
| База данных | SQLAlchemy 2.0 + aiosqlite |
| ИИ | Groq API (Llama 3.3 70B) |
| Планировщик | APScheduler 3.10 |
| Графики | Matplotlib + NumPy |
| PDF-экспорт | ReportLab |
| HTTP-клиент | httpx |
| Конфиг | pydantic-settings |
| Контейнеризация | Docker + docker-compose |

---

## 📁 Структура проекта

```
onestep-bot/
│
├── main.py                        # Точка входа, 35 роутеров
├── Dockerfile                     # Docker-образ
├── docker-compose.yml             # Compose-конфиг
├── deploy.sh                      # Скрипт автодеплоя
├── requirements.txt               # Зависимости
├── .env.example                   # Пример конфига
│
├── app/
│   ├── config.py                  # Настройки (pydantic-settings)
│   ├── i18n.py                    # Интернационализация
│   │
│   ├── database/
│   │   ├── models.py              # 23 SQLAlchemy-модели
│   │   ├── session.py             # async_session_factory
│   │   └── migrate.py             # ALTER TABLE миграции при старте
│   │
│   ├── handlers/                  # 46 хендлеров
│   │   ├── habits.py              # Привычки, стрики, заморозка
│   │   ├── tasks.py               # Задачи, подзадачи, теги
│   │   ├── goals.py               # Цели, ИИ-разбивка на шаги
│   │   ├── events.py              # События и напоминания
│   │   ├── focus.py               # Фокус-таймер
│   │   ├── bets.py                # Ставки на выполнение привычек
│   │   ├── challenges.py          # Публичные и личные челленджи
│   │   ├── ai_dialog.py           # ИИ-чат с памятью
│   │   ├── briefing.py            # Утренний брифинг
│   │   ├── coach.py               # Еженедельный ИИ-коуч
│   │   ├── anti_procrastination.py # Анти-прокрастинация
│   │   ├── achievements.py        # Достижения и XP
│   │   ├── gamification.py        # Уровни, лиги, рейтинги
│   │   ├── daily_challenge.py     # Ежедневные задания
│   │   ├── ghost.py               # Призрак прошлого
│   │   ├── heatmap.py             # Тепловая карта года
│   │   ├── streak_shield.py       # Щит стрика
│   │   ├── buddy.py               # Buddy-система
│   │   ├── social.py              # Профили и лидерборды
│   │   ├── stats.py               # Статистика
│   │   ├── export.py              # Экспорт данных
│   │   ├── payment.py             # Telegram Stars / Premium
│   │   ├── referral.py            # Реферальная программа
│   │   ├── admin.py               # Панель администратора
│   │   ├── delete_account.py      # GDPR-удаление аккаунта
│   │   └── ...
│   │
│   ├── services/                  # 29 сервисов (бизнес-логика)
│   │   ├── ai_service.py          # Интеграция с Groq API
│   │   ├── gamification.py        # XP, уровни, лиги
│   │   ├── dna_service.py         # Архетипы продуктивности
│   │   ├── heatmap_service.py     # Matplotlib-тепловая карта
│   │   ├── smart_push.py          # Умные пуши под архетип
│   │   ├── export_service.py      # CSV, iCal, ZIP
│   │   ├── referral_service.py    # Реферальная система
│   │   └── ...
│   │
│   ├── keyboards/                 # 7 модулей клавиатур
│   ├── middlewares/               # 5 middleware
│   │   ├── access.py              # Контроль доступа
│   │   ├── error_handler.py       # Глобальный перехват ошибок
│   │   └── premium.py             # Проверка Premium-статуса
│   │
│   ├── scheduler/
│   │   └── jobs.py                # 13 cron-задач (APScheduler)
│   │
│   └── utils/                     # Вспомогательные утилиты
│
└── fonts/
    └── DejaVu Sans/               # Шрифты для PDF-экспорта
```

---

## ⚡ Быстрый старт

### Локально

```bash
# 1. Клонировать репозиторий
git clone https://github.com/yourname/onestep-bot.git
cd onestep-bot

# 2. Создать виртуальное окружение
python -m venv .venv
source .venv/bin/activate        # Linux/Mac
# .venv\Scripts\activate         # Windows

# 3. Установить зависимости
pip install -r requirements.txt

# 4. Настроить конфиг
cp .env.example .env
# Открыть .env и заполнить BOT_TOKEN и GROQ_API_KEY

# 5. Запустить
python main.py
```

### Docker (рекомендуется для VPS)

```bash
cp .env.example .env
# Заполнить .env

docker-compose up -d
docker-compose logs -f
```

### Автодеплой на VPS

```bash
# Первый раз — установит Docker и настроит окружение
bash deploy.sh --setup

# Обновление кода
bash deploy.sh    # git pull → rebuild → restart
```

---

## 🔑 Переменные окружения

| Переменная | Обязательна | Описание |
|------------|:-----------:|----------|
| `BOT_TOKEN` | ✅ | Токен от [@BotFather](https://t.me/BotFather) |
| `ADMIN_IDS` | ✅ | Telegram ID администраторов: `[123456789]` |
| `GROQ_API_KEY` | ❌ | Ключ Groq ([console.groq.com](https://console.groq.com)) — без него ИИ недоступен |
| `DATABASE_URL` | ❌ | По умолчанию SQLite. Для прода — PostgreSQL |
| `REDIS_URL` | ❌ | По умолчанию `redis://localhost:6379` |
| `LOG_LEVEL` | ❌ | `DEBUG` / `INFO` / `WARNING`. По умолчанию `INFO` |

---

## 🐳 Docker-деплой

```bash
# Сборка и запуск
docker-compose up -d --build

# Логи в реальном времени
docker-compose logs -f bot

# Перезапуск
docker-compose restart bot

# Остановка
docker-compose down
```

База данных и файлы хранятся в томе `./data` — не удаляются при пересборке образа.

---

## 🗄 База данных

**23 таблицы SQLite** (или PostgreSQL в продакшене):

`users`, `habits`, `habit_logs`, `tasks`, `subtasks`, `goals`, `events`, `focus_sessions`, `achievements`, `user_achievements`, `challenges`, `challenge_participants`, `bets`, `buddy_pairs`, `xp_log`, `streak_shields`, `ai_memory`, `referrals`, `notifications`, `tags`, `task_tags`, `daily_challenges`, `ghost_snapshots`

**Миграции** запускаются автоматически при старте через `run_migrations()` в `app/database/migrate.py`.

> ⚠️ Для production с PostgreSQL рекомендуется использовать Alembic.

---

## 🤖 ИИ-возможности

Все ИИ-функции работают через **Groq API** — бесплатный тариф, модель Llama 3.3 70B.

| Функция | Команда | Описание |
|---------|---------|----------|
| Утренний брифинг | `/briefing` | Персональный план дня на основе задач и привычек |
| Еженедельный коуч | `/coach` | Разбор прогресса за неделю, рекомендации |
| ИИ-чат | `/ai` | Контекстный диалог с памятью о ваших данных |
| ДНК продуктивности | `/dna` | Определение архетипа + персональные стратегии |
| Анти-прокрастинация | `/focus` | Разбивка сложных задач на микрошаги |

Без `GROQ_API_KEY` бот работает полностью — ИИ-кнопки просто скрыты.

---

## 💰 Монетизация

Premium через **Telegram Stars** — нативная оплата без внешних систем.

| Продукт | Стоимость |
|---------|-----------|
| Premium — 1 месяц | 150 ⭐ |
| Premium — 3 месяца | 350 ⭐ (-22%) |
| Premium навсегда | 999 ⭐ |
| Щит стрика 3 дня | 30 ⭐ |
| Щит стрика 7 дней | 50 ⭐ |

**Ставки на привычки:** если привычка не выполнена — Stars автоматически уходят в одну из 5 благотворительных организаций на выбор пользователя.

---

## 🛡 Безопасность

- `GlobalErrorMiddleware` — все исключения перехватываются, пользователь видит понятное сообщение, а не трейсбэк
- `BanMiddleware` — блокировка нарушителей через `/admin`
- `PremiumMiddleware` — проверка доступа к Premium-функциям
- `safe_parse.cb_int()` — защита от инъекций через `callback_data`
- `/delete_account` — GDPR-совместимое полное удаление всех данных пользователя

---

## 📄 Лицензия

MIT — свободное использование, модификация и распространение.
