"""
tags.py — Теги для группировки привычек, целей, задач
Встроены прямо в процесс добавления и редактирования.
Команда /tags — показать всё сгруппированное по тегам.
"""
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy import select

from app.database.models import Goal, Habit, Task, User
from app.database.session import async_session_factory
from app.keyboards.main_menu import kb_main_menu

router = Router()

PRESET_TAGS = ["💼 работа", "📚 учёба", "💪 здоровье", "🏠 дом", "💰 финансы", "🌱 рост"]


class TagStates(StatesGroup):
    entering_tag = State()
    editing_tag  = State()


def kb_tag_presets(selected: list[str], entity: str, entity_id: int):
    """entity = habit | goal | task"""
    builder = InlineKeyboardBuilder()
    for tag in PRESET_TAGS:
        check = "✅ " if tag in selected else ""
        builder.button(text=f"{check}{tag}", callback_data=f"tag_toggle:{entity}:{entity_id}:{tag}")
    builder.button(text="✏️ Свой тег",  callback_data=f"tag_custom:{entity}:{entity_id}")
    builder.button(text="✅ Готово",     callback_data=f"tag_done:{entity}:{entity_id}")
    builder.adjust(2, 2, 2, 2, 1)
    return builder.as_markup()


def parse_tags(tags_str: str | None) -> list[str]:
    if not tags_str:
        return []
    return [t.strip() for t in tags_str.split(",") if t.strip()]


def tags_to_str(tags: list[str]) -> str:
    return ",".join(tags)


# ─── Открыть теги ─────────────────────────────────────────────────────────────

@router.callback_query(F.data.startswith("manage_tags:"))
async def manage_tags(callback: CallbackQuery) -> None:
    parts = callback.data.split(":")
    entity, entity_id = parts[1], int(parts[2])
    obj = await _get_entity(entity, entity_id)
    if not obj:
        await callback.answer("Не найдено")
        return
    selected = parse_tags(obj.tags)
    await callback.message.edit_text(
        f"🏷 <b>Теги</b>\n\nВыбери категории или добавь свою:",
        reply_markup=kb_tag_presets(selected, entity, entity_id),
        parse_mode="HTML"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("tag_toggle:"))
async def tag_toggle(callback: CallbackQuery) -> None:
    parts = callback.data.split(":", 3)
    entity, entity_id, tag = parts[1], int(parts[2]), parts[3]
    obj = await _get_entity(entity, entity_id)
    if not obj:
        await callback.answer()
        return
    selected = parse_tags(obj.tags)
    if tag in selected:
        selected.remove(tag)
    else:
        selected.append(tag)
    await _save_tags(entity, entity_id, tags_to_str(selected))
    await callback.message.edit_reply_markup(
        reply_markup=kb_tag_presets(selected, entity, entity_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("tag_custom:"))
async def tag_custom_start(callback: CallbackQuery, state: FSMContext) -> None:
    parts = callback.data.split(":")
    entity, entity_id = parts[1], int(parts[2])
    await state.update_data(tag_entity=entity, tag_entity_id=entity_id)
    await callback.message.edit_text(
        "✏️ Напиши свой тег:\n<i>Например: спорт, проект X, утро</i>",
        parse_mode="HTML"
    )
    await state.set_state(TagStates.entering_tag)
    await callback.answer()


@router.message(TagStates.entering_tag)
async def tag_custom_save(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    entity, entity_id = data["tag_entity"], data["tag_entity_id"]
    new_tag = message.text.strip()[:30]
    obj = await _get_entity(entity, entity_id)
    selected = parse_tags(obj.tags if obj else None)
    if new_tag not in selected:
        selected.append(new_tag)
    await _save_tags(entity, entity_id, tags_to_str(selected))
    await state.clear()
    await message.answer(
        f"✅ Тег «{new_tag}» добавлен!",
        reply_markup=kb_tag_presets(selected, entity, entity_id)
    )


@router.callback_query(F.data.startswith("tag_done:"))
async def tag_done(callback: CallbackQuery) -> None:
    await callback.message.edit_text("✅ Теги сохранены!", reply_markup=kb_main_menu())
    await callback.answer()


# ─── /tags — просмотр по тегам ────────────────────────────────────────────────

@router.message(Command("tags"))
async def cmd_tags(message: Message) -> None:
    async with async_session_factory() as session:
        user_result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = user_result.scalar_one_or_none()
        if not user:
            await message.answer("Сначала /start")
            return

        habits = list((await session.execute(
            select(Habit).where(Habit.user_id == user.id, Habit.is_active == True)
        )).scalars().all())
        goals = list((await session.execute(
            select(Goal).where(Goal.user_id == user.id, Goal.is_active == True)
        )).scalars().all())
        tasks = list((await session.execute(
            select(Task).where(Task.user_id == user.id, Task.is_done == False)
        )).scalars().all())

    # Группируем по тегам
    tag_map: dict[str, list] = {}
    for item in habits + goals + tasks:
        for tag in parse_tags(item.tags):
            tag_map.setdefault(tag, []).append(item)

    if not tag_map:
        await message.answer("🏷 Тегов пока нет.\nДобавь теги к привычкам, целям или задачам.")
        return

    lines = ["🏷 <b>По тегам</b>\n"]
    for tag, items in sorted(tag_map.items()):
        lines.append(f"\n<b>{tag}</b> ({len(items)}):")
        for item in items[:5]:
            lines.append(f"  · {item.action if hasattr(item, 'action') else item.title}")
        if len(items) > 5:
            lines.append(f"  <i>...ещё {len(items) - 5}</i>")

    await message.answer("\n".join(lines), parse_mode="HTML", reply_markup=kb_main_menu())


# ─── Хелперы ──────────────────────────────────────────────────────────────────

async def _get_entity(entity: str, entity_id: int):
    async with async_session_factory() as session:
        if entity == "habit":
            r = await session.execute(select(Habit).where(Habit.id == entity_id))
        elif entity == "goal":
            r = await session.execute(select(Goal).where(Goal.id == entity_id))
        else:
            r = await session.execute(select(Task).where(Task.id == entity_id))
        return r.scalar_one_or_none()


async def _save_tags(entity: str, entity_id: int, tags_str: str) -> None:
    async with async_session_factory() as session:
        if entity == "habit":
            r = await session.execute(select(Habit).where(Habit.id == entity_id))
        elif entity == "goal":
            r = await session.execute(select(Goal).where(Goal.id == entity_id))
        else:
            r = await session.execute(select(Task).where(Task.id == entity_id))
        obj = r.scalar_one_or_none()
        if obj:
            obj.tags = tags_str
            await session.commit()