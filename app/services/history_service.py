"""
history_service.py — Управление историей ИИ-диалога между сессиями.

Концепция:
- Каждая сессия диалога имеет UUID (session_id)
- Хранится до MAX_SESSIONS_KEPT последних сессий
- При старте нового диалога — ИИ видит краткое резюме прошлых сессий
- Резюме генерируется автоматически при завершении сессии (>= 4 сообщений)
- Пользователь может посмотреть историю и очистить её
"""
import uuid
from datetime import datetime, timedelta

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import MessageHistory

MAX_HISTORY_IN_CONTEXT = 10   # последних сообщений текущей сессии
MAX_SESSIONS_KEPT      = 5    # сессий храним в БД
MIN_MESSAGES_TO_SUMMARIZE = 4 # минимум сообщений для генерации резюме


def new_session_id() -> str:
    return str(uuid.uuid4())[:8]


async def get_session_messages(
    session: AsyncSession,
    user_id: int,
    session_id: str,
    limit: int = MAX_HISTORY_IN_CONTEXT,
) -> list[MessageHistory]:
    """Возвращает сообщения текущей сессии (без summary-записей)."""
    result = await session.execute(
        select(MessageHistory)
        .where(
            MessageHistory.user_id   == user_id,
            MessageHistory.session_id == session_id,
            MessageHistory.role      != "summary",
        )
        .order_by(MessageHistory.timestamp.desc())
        .limit(limit)
    )
    return list(reversed(result.scalars().all()))


async def get_past_summaries(
    session: AsyncSession,
    user_id: int,
    current_session_id: str,
) -> list[str]:
    """Возвращает резюме прошлых сессий (не текущей)."""
    result = await session.execute(
        select(MessageHistory)
        .where(
            MessageHistory.user_id    == user_id,
            MessageHistory.role       == "summary",
            MessageHistory.session_id != current_session_id,
        )
        .order_by(MessageHistory.timestamp.desc())
        .limit(MAX_SESSIONS_KEPT)
    )
    summaries = list(reversed(result.scalars().all()))
    return [s.content for s in summaries]


async def save_message(
    session: AsyncSession,
    user_id: int,
    session_id: str,
    role: str,
    content: str,
) -> None:
    """Сохраняет одно сообщение диалога."""
    session.add(MessageHistory(
        user_id=user_id,
        session_id=session_id,
        role=role,
        content=content,
    ))
    await session.commit()


async def summarize_and_close_session(
    session: AsyncSession,
    user_id: int,
    session_id: str,
    groq_api_key: str,
) -> str | None:
    """
    Генерирует резюме завершённой сессии и сохраняет его.
    Возвращает текст резюме или None если сообщений мало.
    """
    messages = await get_session_messages(session, user_id, session_id, limit=50)

    if len(messages) < MIN_MESSAGES_TO_SUMMARIZE:
        return None

    # Формируем диалог для резюме
    dialog_text = "\n".join(
        f"{'Пользователь' if m.role == 'user' else 'ИИ'}: {m.content[:200]}"
        for m in messages
    )

    prompt = (
        "Сделай краткое резюме этого диалога в 2-3 предложениях. "
        "Что обсуждали, какие выводы сделали, на чём остановились. "
        "Пиши от третьего лица, нейтрально.\n\n"
        f"Диалог:\n{dialog_text}"
    )

    summary_text = None
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_api_key}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 150,
                    "temperature": 0.3,
                }
            )
            summary_text = r.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        # Если не удалось — делаем простое резюме
        summary_text = f"Обсуждали {len(messages) // 2} тем. Сессия от {datetime.now().strftime('%d.%m %H:%M')}."

    # Сохраняем резюме как отдельную запись
    session.add(MessageHistory(
        user_id=user_id,
        session_id=session_id,
        role="summary",
        content=summary_text,
    ))

    # Удаляем старые сессии если их больше MAX_SESSIONS_KEPT
    await _cleanup_old_sessions(session, user_id)
    await session.commit()

    return summary_text


async def get_history_overview(
    session: AsyncSession,
    user_id: int,
) -> list[dict]:
    """
    Возвращает список прошлых сессий для отображения пользователю.
    [{session_id, timestamp, summary, message_count}]
    """
    # Все резюме
    summaries_r = await session.execute(
        select(MessageHistory)
        .where(MessageHistory.user_id == user_id, MessageHistory.role == "summary")
        .order_by(MessageHistory.timestamp.desc())
        .limit(MAX_SESSIONS_KEPT)
    )
    summaries = list(summaries_r.scalars().all())

    result = []
    for s in summaries:
        # Считаем сообщения этой сессии
        count_r = await session.execute(
            select(MessageHistory)
            .where(
                MessageHistory.user_id    == user_id,
                MessageHistory.session_id == s.session_id,
                MessageHistory.role       != "summary",
            )
        )
        count = len(count_r.scalars().all())
        result.append({
            "session_id": s.session_id,
            "timestamp":  s.timestamp,
            "summary":    s.content,
            "msg_count":  count,
        })
    return result


async def clear_history(session: AsyncSession, user_id: int) -> int:
    """Удаляет всю историю диалогов. Возвращает количество удалённых записей."""
    result = await session.execute(
        select(MessageHistory).where(MessageHistory.user_id == user_id)
    )
    records = result.scalars().all()
    count = len(records)
    await session.execute(
        delete(MessageHistory).where(MessageHistory.user_id == user_id)
    )
    await session.commit()
    return count


async def _cleanup_old_sessions(session: AsyncSession, user_id: int) -> None:
    """Удаляет самые старые сессии если их больше MAX_SESSIONS_KEPT."""
    summaries_r = await session.execute(
        select(MessageHistory)
        .where(MessageHistory.user_id == user_id, MessageHistory.role == "summary")
        .order_by(MessageHistory.timestamp.asc())
    )
    all_summaries = list(summaries_r.scalars().all())

    if len(all_summaries) > MAX_SESSIONS_KEPT:
        old = all_summaries[:len(all_summaries) - MAX_SESSIONS_KEPT]
        for s in old:
            await session.execute(
                delete(MessageHistory).where(
                    MessageHistory.user_id    == user_id,
                    MessageHistory.session_id == s.session_id,
                )
            )