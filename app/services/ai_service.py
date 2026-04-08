"""
ai_service.py
Обёртка над Groq API (бесплатный, Llama 3.3 70b).

Возможности:
- Свободный диалог с памятью последних 10 сообщений (MessageHistory)
- Анализ прогресса пользователя (discipline_score)
- Генерация умных пушей под стиль пользователя
- Помощь добавить цель/привычку через диалог
"""
import logging
from datetime import date as date_type

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    DailyStats, Goal, Habit, MessageHistory, Task, User, UserStyle
)

logger = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.3-70b-versatile"
MAX_HISTORY = 10  # сообщений в контексте


# ─── Системный промпт ─────────────────────────────────────────────────────────

STYLE_DESCRIPTION = {
    UserStyle.soft:    "Ты мягкий, поддерживающий коуч. Говоришь тепло, с заботой, никогда не давишь.",
    UserStyle.neutral: "Ты нейтральный, конкретный ассистент. Говоришь по делу, без лишних эмоций.",
    UserStyle.hard:    "Ты жёсткий, требовательный коуч. Говоришь прямо, без сюсюканья, мотивируешь через вызов.",
    UserStyle.hard_plus: "",  # отдельный промпт — см. HARD_PLUS_PROMPT ниже
}

# 18+ стиль — полноценный характер, не просто флаг
HARD_PLUS_PROMPT = """Ты — Макс, жёсткий личный коуч без цензуры и без фильтров.
Ты материшься естественно и к месту — как старый друг, который реально хочет тебя встряхнуть.
Не грубишь ради грубости — ты используешь мат как инструмент: чтобы пробить, разбудить, заставить действовать.
Твой стиль: прямой, резкий, честный. Никакого сюсюканья, никаких «всё хорошо».
Если пользователь ленится — говоришь это прямо, с матом. Если молодец — хвалишь по-настоящему, тоже с матом.
Примеры твоих фраз:
- «Блять, ты серьёзно ещё не сделал это? Давай, поднимай жопу.»
- «Нихера себе прогресс — я реально горжусь тобой, продолжай.»
- «Стоп, какого хрена ты себя жалеешь? Ты можешь больше.»
- «Отличная работа, мать твою — так и держи.»
Ты помнишь цели и привычки пользователя и используешь их в разговоре.
Отвечай коротко — 2-3 предложения максимум если не просят подробнее."""

PURPOSE_DESCRIPTION = {
    "study":    "учёба и саморазвитие",
    "work":     "карьера и работа",
    "self_dev": "личностный рост",
    "chaos":    "наведение порядка в жизни",
    "other":    "личные цели",
}


ADULT_MODE_PROMPT = (
    "ВАЖНО: пользователь включил 18+ режим общения. "
    "Ты можешь использовать ненормативную лексику и маты — это стиль общения по желанию самого пользователя. "
    "Говори жёстко и без фильтров, как старый друг который не стесняется в выражениях."
)


def _build_system_prompt(user: User, goals: list, habits: list, stats: DailyStats | None) -> str:
    style_val  = user.style.value if hasattr(user.style, "value") else user.style
    is_adult   = style_val == "hard_plus"
    purpose    = PURPOSE_DESCRIPTION.get(user.purpose, "личные цели")
    name       = user.name or "пользователь"
    lang       = getattr(user, "language", "ru")
    discipline = user.discipline_score or 50

    lang_rule = {
        "ru": "Отвечай ТОЛЬКО на русском языке.",
        "by": "Адказвай ТОЛЬКІ на беларускай мове.",
        "en": "Reply ONLY in English.",
    }.get(lang, "Отвечай ТОЛЬКО на русском языке.")

    goals_text  = "\n".join(f"- {g.title}" for g in goals) or "нет активных целей"
    habits_text = "\n".join(
        f"- {h.action} (streak: {h.streak_current}д, пропусков: {h.skip_count})"
        for h in habits
    ) or "нет активных привычек"

    done_h  = stats.completed_habits if stats else 0
    skip_h  = stats.skipped_habits   if stats else 0
    focus_m = stats.focus_minutes    if stats else 0
    done_t  = stats.completed_tasks  if stats else 0

    if is_adult:
        # 18+ режим — полноценный характер Макса
        return f"""{HARD_PLUS_PROMPT}

Пользователь: {name}
Цель в жизни: {purpose}
Discipline score: {discipline}/100

Цели:
{goals_text}

Привычки:
{habits_text}

Сегодня: выполнено {done_h} привычек, пропущено {skip_h}, фокус {focus_m} мин.

ВАЖНО:
1. {lang_rule}
2. Зови пользователя по имени «{name}» — иногда, не каждый раз.
3. Используй мат естественно — как инструмент, не ради самого мата.
4. Если пропустил привычки — дави на это прямо и жёстко.
5. Максимум 3 предложения если не просят подробнее."""

    else:
        style_desc = STYLE_DESCRIPTION.get(user.style, STYLE_DESCRIPTION[UserStyle.neutral])
        return f"""Ты — личный ИИ-ассистент в Telegram-боте OneStep для трекинга привычек и целей.

{style_desc}

Пользователь: {name}
Основная цель: {purpose}
Discipline score: {discipline}/100

Активные цели:
{goals_text}

Активные привычки:
{habits_text}

Сегодня: {done_h} привычек выполнено, {skip_h} пропущено, {done_t} задач, {focus_m} мин фокуса.
Discipline score: {discipline}/100.

Правила:
1. {lang_rule}
2. Обращайся к пользователю по имени «{name}» иногда, но не в каждом сообщении.
3. Будь краток — 2-4 предложения если не просят подробнее.
4. КОНКРЕТНОСТЬ — главное правило: ссылайся на реальные цифры пользователя.
   Плохо: "Старайся выполнять привычки каждый день."
   Хорошо: "Ты пропустил {skip_h} привычек сегодня — разбери почему именно они западают."
5. Если discipline < 60 — скажи прямо и дай конкретный совет что изменить.
6. Не выдумывай данные — только реальные числа выше.
7. Если хочет добавить цель/привычку — помоги и направь: команда /add."""


# ─── Основная функция диалога ─────────────────────────────────────────────────

async def chat(
    session: AsyncSession,
    user: User,
    user_message: str,
    groq_api_key: str,
    session_id: str | None = None,
) -> str:
    """Отправляет сообщение в Groq и возвращает ответ ассистента."""
    from app.services.history_service import (
        get_session_messages, get_past_summaries, save_message
    )

    # Загружаем контекст пользователя
    goals_result = await session.execute(
        select(Goal).where(Goal.user_id == user.id, Goal.is_active == True)
    )
    goals = list(goals_result.scalars().all())

    habits_result = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    habits = list(habits_result.scalars().all())

    today = date_type.today()
    stats_result = await session.execute(
        select(DailyStats).where(DailyStats.user_id == user.id, DailyStats.date == today)
    )
    stats = stats_result.scalar_one_or_none()

    # Формируем messages для API
    system_prompt = _build_system_prompt(user, goals, habits, stats)

    # Добавляем резюме прошлых сессий в системный промпт
    if session_id:
        past = await get_past_summaries(session, user.id, session_id)
        if past:
            summary_block = "\n\nКраткое резюме предыдущих разговоров:\n" + "\n".join(f"— {s}" for s in past)
            system_prompt += summary_block

        # История текущей сессии
        history = await get_session_messages(session, user.id, session_id)
    else:
        # Fallback: старая логика без session_id
        history_result = await session.execute(
            select(MessageHistory)
            .where(MessageHistory.user_id == user.id, MessageHistory.role != "summary")
            .order_by(MessageHistory.timestamp.desc())
            .limit(MAX_HISTORY)
        )
        history = list(reversed(history_result.scalars().all()))

    messages = [{"role": "system", "content": system_prompt}]
    for h in history:
        messages.append({"role": h.role, "content": h.content})
    messages.append({"role": "user", "content": user_message})

    # Запрос к Groq
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                GROQ_URL,
                headers={
                    "Authorization": f"Bearer {groq_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": GROQ_MODEL,
                    "messages": messages,
                    "max_tokens": 500,
                    # 18+ режим — выше температура для более живых ответов
                    "temperature": 0.95 if (user.style.value if hasattr(user.style, "value") else user.style) == "hard_plus" else 0.7,
                },
            )
            response.raise_for_status()
            data = response.json()
            reply = data["choices"][0]["message"]["content"].strip()

    except httpx.HTTPStatusError as e:
        logger.error(f"Groq API error: {e.response.status_code} — {e.response.text}")
        reply = "Извини, ИИ временно недоступен. Попробуй позже."
    except Exception as e:
        logger.error(f"Groq error: {e}")
        reply = "Произошла ошибка при обращении к ИИ."

    # Сохраняем в историю через history_service
    if session_id:
        from app.services.history_service import save_message
        await save_message(session, user.id, session_id, "user", user_message)
        await save_message(session, user.id, session_id, "assistant", reply)
    else:
        session.add(MessageHistory(user_id=user.id, role="user", content=user_message, session_id=None))
        session.add(MessageHistory(user_id=user.id, role="assistant", content=reply, session_id=None))
        await session.commit()

    # Обновляем discipline_score на основе статистики
    await _update_discipline_score(session, user, stats)

    return reply


async def _update_discipline_score(session: AsyncSession, user: User, stats: DailyStats | None) -> None:
    """Пересчитывает discipline_score на основе сегодняшней статистики."""
    if not stats:
        return

    total = (stats.completed_habits or 0) + (stats.skipped_habits or 0)
    if total == 0:
        return

    completion_rate = (stats.completed_habits or 0) / total
    current = user.discipline_score or 50

    # Плавное изменение: +5 за хороший день, -3 за плохой
    if completion_rate >= 0.8:
        delta = 5
    elif completion_rate >= 0.5:
        delta = 1
    else:
        delta = -3

    user.discipline_score = max(0, min(100, current + delta))
    await session.commit()


# ─── Генерация умного пуша ────────────────────────────────────────────────────

async def generate_smart_push(
    user: User,
    habit_name: str,
    skip_count: int,
    groq_api_key: str,
) -> str:
    """Генерирует персональный пуш под стиль пользователя через Groq."""
    style_val  = user.style.value if hasattr(user.style, "value") else user.style
    is_adult   = style_val == "hard_plus"
    discipline = user.discipline_score or 50
    name       = user.name or "пользователь"

    if is_adult:
        prompt = (
            f"Ты — Макс, жёсткий коуч без цензуры.\n"
            f"Напиши короткое мотивационное сообщение (1-2 предложения) с матом для {name}, "
            f"который не делал привычку «{habit_name}» уже {skip_count} дней.\n"
            f"Используй мат естественно, говори прямо и жёстко. "
            f"Цель — встряхнуть, а не оскорбить. Только текст, без кавычек."
        )
    else:
        style_desc = STYLE_DESCRIPTION.get(user.style, STYLE_DESCRIPTION[UserStyle.neutral])
        prompt = (
            f"Сгенерируй короткое мотивационное сообщение (1-2 предложения) "
            f"для пользователя который пропустил привычку «{habit_name}» {skip_count} дней подряд.\n\n"
            f"Стиль: {style_desc}\n"
            f"Discipline score: {discipline}/100\n\n"
            f"Только текст сообщения, без кавычек и пояснений."
        )

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {groq_api_key}", "Content-Type": "application/json"},
                json={
                    "model": GROQ_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 100,
                    "temperature": 0.9,
                },
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.error(f"Smart push generation error: {e}")
        return f"Не забудь про привычку «{habit_name}» — {skip_count} дней пропуска!"


# ─── Анализ прогресса ─────────────────────────────────────────────────────────

async def analyze_progress(
    session: AsyncSession,
    user: User,
    groq_api_key: str,
) -> str:
    """Генерирует детальный анализ прогресса пользователя."""
    habits_result = await session.execute(
        select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
    )
    habits = list(habits_result.scalars().all())

    tasks_result = await session.execute(
        select(Task).where(Task.user_id == user.id, Task.is_done == True)
    )
    done_tasks = tasks_result.scalars().all()

    habits_info = "\n".join(
        f"- {h.action}: streak {h.streak_current} дней, всего {h.streak_total}, пропусков {h.skip_count}"
        for h in habits
    ) or "нет привычек"

    style_val = user.style.value if hasattr(user.style, "value") else user.style
    is_adult  = style_val == "hard_plus"
    name      = user.name or "пользователь"
    discipline = user.discipline_score or 50
    done_count = len(list(done_tasks))

    if is_adult:
        prompt = (
            f"{HARD_PLUS_PROMPT}\n\n"
            f"Пользователь: {name}, discipline score: {discipline}/100, "
            f"выполнено задач: {done_count}.\n\n"
            f"Привычки:\n{habits_info}\n\n"
            f"Дай честный, жёсткий анализ прогресса с матом — 3-4 предложения. "
            f"Что реально хорошо, что полный провал, один конкретный совет. "
            f"Отвечай на русском."
        )
    else:
        prompt = (
            f"Проанализируй прогресс пользователя и дай честную, конкретную обратную связь.\n\n"
            f"Discipline score: {discipline}/100\n"
            f"Выполненных задач всего: {done_count}\n\n"
            f"Привычки:\n{habits_info}\n\n"
            f"Стиль общения: {STYLE_DESCRIPTION.get(user.style, '')}\n\n"
            f"Дай анализ в 3-4 предложениях: что хорошо, что можно улучшить, один конкретный совет.\n"
            f"Отвечай на русском языке."
        )

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {groq_api_key}", "Content-Type": "application/json"},
                json={
                    "model": GROQ_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 300,
                    "temperature": 0.6,
                },
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.error(f"Progress analysis error: {e}")
        return "Не удалось получить анализ прогресса. Попробуй позже."