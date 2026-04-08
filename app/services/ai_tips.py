"""
ai_tips.py — Подсказки от ИИ при добавлении привычки/цели
Вызывается после сохранения — даёт короткий совет как лучше выстроить привычку
"""
import logging
import httpx
from app.database.models import User, UserStyle

logger = logging.getLogger(__name__)
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.3-70b-versatile"

STYLE_TONE = {
    UserStyle.soft:    "тёплым, поддерживающим тоном",
    UserStyle.neutral: "нейтральным, конкретным тоном",
    UserStyle.hard:    "прямым, требовательным тоном",
}


async def get_habit_tip(user: User, habit_action: str, groq_api_key: str) -> str | None:
    """Возвращает короткий совет по новой привычке или None если нет ключа."""
    if not groq_api_key:
        return None
    tone = STYLE_TONE.get(user.style, STYLE_TONE[UserStyle.neutral])
    prompt = (
        f"Пользователь добавил привычку: «{habit_action}».\n"
        f"Дай один короткий практичный совет (1-2 предложения) как лучше её выстроить. "
        f"Говори {tone}. Только совет, без вступления."
    )
    return await _ask_groq(prompt, groq_api_key)


async def get_goal_tip(user: User, goal_title: str, goal_type: str, groq_api_key: str) -> str | None:
    """Возвращает совет по новой цели."""
    if not groq_api_key:
        return None
    tone = STYLE_TONE.get(user.style, STYLE_TONE[UserStyle.neutral])
    g_type = "глобальная долгосрочная" if goal_type == "global" else "локальная краткосрочная"
    prompt = (
        f"Пользователь добавил {g_type} цель: «{goal_title}».\n"
        f"Дай один конкретный совет (1-2 предложения) как двигаться к ней. "
        f"Говори {tone}. Только совет."
    )
    return await _ask_groq(prompt, groq_api_key)


async def _ask_groq(prompt: str, api_key: str) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": GROQ_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": 120,
                    "temperature": 0.7,
                },
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.warning(f"AI tip error: {e}")
        return None