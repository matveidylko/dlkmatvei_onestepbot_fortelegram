"""
photo_tasks.py — Фото -> задачи/цели через ИИ (Premium)
Пользователь отправляет фото (скриншот, список от руки, заметки)
ИИ извлекает задачи и предлагает добавить их в бот
"""
import base64
import logging
import re

import httpx
from aiogram import F, Router
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.config import settings
from app.database.models import User
from app.database.session import async_session_factory
from app.i18n import t
from app.keyboards.main_menu import kb_main_menu
from app.middlewares.premium import can_use_pdf, kb_upgrade
from app.services.task_service import create_task

router = Router()
logger = logging.getLogger(__name__)

# Кэш извлечённых задач до подтверждения добавления
_photo_tasks_cache: dict[int, list[str]] = {}


def kb_photo_results(tasks: list[str], lang: str = "ru"):
    builder = InlineKeyboardBuilder()
    for i, task in enumerate(tasks):
        builder.button(text=f"✅ {task[:35]}", callback_data=f"photo_add:{i}")
    builder.button(text="➕ Добавить все", callback_data="photo_add:all")
    builder.button(text="❌ Отмена",       callback_data="back:main")
    builder.adjust(1)
    return builder.as_markup()


# ─── Входящее фото ────────────────────────────────────────────────────────────

@router.message(F.photo)
async def handle_photo(message: Message) -> None:
    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = r.scalar_one_or_none()

    if not user:
        return

    lang = getattr(user, "language", "ru")

    # Проверка Premium
    ok, msg = await can_use_pdf(user)
    if not ok:
        await message.answer(
            t("photo_premium", lang),
            reply_markup=kb_upgrade(),
            parse_mode="HTML"
        )
        return

    if not settings.GROQ_API_KEY:
        await message.answer("GROQ_API_KEY не настроен")
        return

    status_msg = await message.answer(t("photo_analyzing", lang))

    try:
        photo = message.photo[-1]
        file = await message.bot.get_file(photo.file_id)
        file_bytes = await message.bot.download_file(file.file_path)
        image_b64 = base64.b64encode(file_bytes.read()).decode("utf-8")

        tasks = await _extract_tasks_from_image(image_b64, user, lang)

        if not tasks:
            await status_msg.edit_text(
                "Не удалось извлечь задачи из изображения.\n"
                "Попробуй фото с чётким текстом или списком.",
                reply_markup=kb_main_menu(lang)
            )
            return

        _photo_tasks_cache[message.from_user.id] = tasks

        lines = [t("photo_result", lang) + "\n"]
        for i, task in enumerate(tasks, 1):
            lines.append(f"{i}. {task}")

        await status_msg.edit_text(
            "\n".join(lines),
            reply_markup=kb_photo_results(tasks, lang),
            parse_mode="HTML"
        )

    except Exception as e:
        logger.error(f"Photo tasks error: {e}")
        await status_msg.edit_text(
            "Ошибка при анализе. Попробуй позже.",
            reply_markup=kb_main_menu(lang)
        )


# ─── Добавление задач ─────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("photo_add:"))
async def photo_add_task(callback: CallbackQuery) -> None:
    value = callback.data.split(":")[1]
    tg_id = callback.from_user.id
    tasks = _photo_tasks_cache.get(tg_id, [])

    async with async_session_factory() as session:
        r = await session.execute(select(User).where(User.telegram_id == tg_id))
        user = r.scalar_one_or_none()
        if not user:
            await callback.answer("Ошибка")
            return

        lang = getattr(user, "language", "ru")

        if value == "all":
            for task_name in tasks:
                await create_task(session, user_id=user.id, action=task_name)
            count = len(tasks)
            _photo_tasks_cache.pop(tg_id, None)
            await callback.message.edit_text(
                f"Добавлено {count} задач!",
                reply_markup=kb_main_menu(lang)
            )
            await callback.answer(f"{count} задач добавлено!")
        else:
            idx = int(value)
            if idx >= len(tasks):
                await callback.answer("Не найдено")
                return
            task_name = tasks[idx]
            await create_task(session, user_id=user.id, action=task_name)
            tasks.pop(idx)
            _photo_tasks_cache[tg_id] = tasks
            await callback.answer(f"'{task_name[:25]}' добавлена!")
            if tasks:
                await callback.message.edit_reply_markup(
                    reply_markup=kb_photo_results(tasks, lang)
                )
            else:
                _photo_tasks_cache.pop(tg_id, None)
                await callback.message.edit_text(
                    "Все задачи добавлены!",
                    reply_markup=kb_main_menu(lang)
                )


# ─── Vision AI ────────────────────────────────────────────────────────────────

async def _extract_tasks_from_image(image_b64: str, user: User, lang: str) -> list[str]:
    lang_instruction = {
        "ru": "Отвечай на русском.",
        "by": "Адказвай на беларускай.",
        "en": "Reply in English.",
    }.get(lang, "Отвечай на русском.")

    prompt = (
        f"Извлеки список задач, дел или пунктов из изображения.\n"
        f"Это может быть список от руки, скриншот заметок, фото доски или to-do.\n"
        f"Верни ТОЛЬКО нумерованный список: 1. Задача\n"
        f"Без вступлений и пояснений. {lang_instruction}\n"
        f"Если задач нет — верни пустую строку."
    )

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"},
                json={
                    "model": "llama-3.2-11b-vision-preview",
                    "messages": [{
                        "role": "user",
                        "content": [
                            {"type": "image_url",
                             "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                            {"type": "text", "text": prompt}
                        ]
                    }],
                    "max_tokens": 500,
                    "temperature": 0.3,
                }
            )
            r.raise_for_status()
            raw = r.json()["choices"][0]["message"]["content"].strip()

        tasks = []
        for line in raw.split("\n"):
            line = line.strip()
            if not line:
                continue
            clean = re.sub(r'^[\d]+[.)]\s*', '', line).strip()
            if clean and len(clean) > 2:
                tasks.append(clean[:100])
        return tasks[:10]

    except Exception as e:
        logger.error(f"Vision API error: {e}")
        return []