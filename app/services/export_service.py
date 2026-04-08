"""
export_service.py — Экспорт данных пользователя в PDF и CSV
"""
import csv
import io
import os
import logging
from datetime import date as date_type

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Achievement, Goal, Habit, HabitLog, Task, User
from app.services.achievements import ACHIEVEMENTS

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

logger = logging.getLogger(__name__)

_FONTS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "fonts")


def _register_fonts():
    try:
        pdfmetrics.registerFont(TTFont("DejaVu",      os.path.join(_FONTS_DIR, "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", os.path.join(_FONTS_DIR, "DejaVuSans-Bold.ttf")))
    except Exception:
        pass

_register_fonts()

# ─── PDF ──────────────────────────────────────────────────────────────────────

async def generate_pdf(session: AsyncSession, user: User) -> bytes:
    """Генерирует PDF-отчёт и возвращает байты."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2*cm, bottomMargin=2*cm,
    )

    styles = getSampleStyleSheet()
    title_style  = ParagraphStyle("Title",  fontSize=20, fontName="DejaVu-Bold",
                                   spaceAfter=6, textColor=colors.HexColor("#1a1a2e"))
    h2_style     = ParagraphStyle("H2",     fontSize=14, fontName="DejaVu-Bold",
                                   spaceBefore=14, spaceAfter=6, textColor=colors.HexColor("#16213e"))
    h3_style     = ParagraphStyle("H3",     fontSize=11, fontName="DejaVu-Bold",
                                   spaceBefore=8, spaceAfter=4, textColor=colors.HexColor("#0f3460"))
    normal_style = ParagraphStyle("Normal", fontSize=10, fontName="DejaVu",
                                   spaceAfter=3, leading=14)
    small_style  = ParagraphStyle("Small",  fontSize=8,  fontName="DejaVu",
                                   textColor=colors.grey)

    story = []
    today = date_type.today().strftime("%d.%m.%Y")

    # ── Заголовок ──
    story.append(Paragraph(f"OneStep — Отчёт пользователя", title_style))
    story.append(Paragraph(f"Имя: {user.name or user.username or 'Не указано'} · Дата: {today}", small_style))
    story.append(Paragraph(f"Discipline Score: {user.discipline_score}/100", normal_style))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#e0e0e0")))
    story.append(Spacer(1, 0.3*cm))

    # ── Цели ──
    goals = list((await session.execute(
        select(Goal).where(Goal.user_id == user.id)
        .order_by(Goal.is_active.desc(), Goal.created_at.desc())
    )).scalars().all())

    story.append(Paragraph(f"Цели ({len(goals)})", h2_style))
    if goals:
        data = [["Название", "Тип", "Дедлайн", "Статус"]]
        for g in goals:
            status   = "Достигнута" if g.is_achieved else "Активна" if g.is_active else "Архив"
            deadline = g.deadline.strftime("%d.%m.%Y") if g.deadline else "—"
            gtype    = "Глобальная" if g.type == "global" else "Локальная"
            data.append([g.title[:40], gtype, deadline, status])
        story.append(_make_table(data))
    else:
        story.append(Paragraph("Целей нет.", normal_style))
    story.append(Spacer(1, 0.3*cm))

    # ── Привычки ──
    habits = list((await session.execute(
        select(Habit).where(Habit.user_id == user.id)
        .order_by(Habit.is_active.desc(), Habit.streak_current.desc())
    )).scalars().all())

    story.append(Paragraph(f"Привычки ({len(habits)})", h2_style))
    if habits:
        data = [["Привычка", "Стрик", "Всего", "Пропусков", "Время"]]
        for h in habits:
            data.append([
                h.action[:35],
                str(h.streak_current),
                str(h.streak_total),
                str(h.skip_count),
                h.remind_at or "—"
            ])
        story.append(_make_table(data))
    else:
        story.append(Paragraph("Привычек нет.", normal_style))
    story.append(Spacer(1, 0.3*cm))

    # ── Задачи ──
    tasks_active = list((await session.execute(
        select(Task).where(Task.user_id == user.id, Task.is_done == False)
        .order_by(Task.due_date.asc())
    )).scalars().all())
    tasks_done = list((await session.execute(
        select(Task).where(Task.user_id == user.id, Task.is_done == True)
        .order_by(Task.created_at.desc()).limit(20)
    )).scalars().all())

    story.append(Paragraph(f"Задачи", h2_style))
    story.append(Paragraph(f"Активные ({len(tasks_active)}):", h3_style))
    if tasks_active:
        data = [["Задача", "Дата", "Приоритет"]]
        pmap = {1: "Высокий", 2: "Средний", 3: "Низкий"}
        for t in tasks_active:
            data.append([
                t.action[:40],
                t.due_date.strftime("%d.%m.%Y") if t.due_date else "—",
                pmap.get(t.priority, "—")
            ])
        story.append(_make_table(data))
    else:
        story.append(Paragraph("Нет активных задач.", normal_style))

    story.append(Paragraph(f"Выполненные (последние {len(tasks_done)}):", h3_style))
    if tasks_done:
        data = [["Задача"]]
        for t in tasks_done:
            data.append([t.action[:55]])
        story.append(_make_table(data))
    story.append(Spacer(1, 0.3*cm))

    # ── Достижения ──
    achievements = list((await session.execute(
        select(Achievement).where(Achievement.user_id == user.id)
        .order_by(Achievement.unlocked_at.asc())
    )).scalars().all())

    story.append(Paragraph(f"Достижения ({len(achievements)}/{len(ACHIEVEMENTS)})", h2_style))
    if achievements:
        data = [["Бейдж", "Описание", "Дата"]]
        for a in achievements:
            info = ACHIEVEMENTS.get(a.code, {"emoji": "🏅", "title": a.code, "desc": ""})
            data.append([
                f"{info['emoji']} {info['title']}",
                info["desc"],
                a.unlocked_at.strftime("%d.%m.%Y")
            ])
        story.append(_make_table(data))
    else:
        story.append(Paragraph("Достижений пока нет.", normal_style))

    doc.build(story)
    return buf.getvalue()


def _make_table(data: list) -> Table:
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1,  0), colors.HexColor("#16213e")),
        ("TEXTCOLOR",    (0, 0), (-1,  0), colors.white),
        ("FONTNAME",     (0, 0), (-1,  0), "DejaVu-Bold"),
        ("FONTSIZE",     (0, 0), (-1, -1), 9),
        ("FONTNAME",     (0, 1), (-1, -1), "DejaVu"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f5f5")]),
        ("GRID",         (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
        ("TOPPADDING",   (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0, 0), (-1, -1), 4),
        ("LEFTPADDING",  (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


# ─── CSV ──────────────────────────────────────────────────────────────────────

async def generate_csv(session: AsyncSession, user: User, data_type: str) -> bytes:
    """
    data_type: "habits" | "tasks" | "goals" | "full"
    Возвращает байты CSV в UTF-8 с BOM (для Excel).
    """
    buf = io.StringIO()

    if data_type == "habits":
        writer = csv.writer(buf)
        writer.writerow(["Привычка", "Стрик текущий", "Стрик всего", "Пропусков", "Время", "Дни", "Активна"])
        habits = list((await session.execute(
            select(Habit).where(Habit.user_id == user.id)
        )).scalars().all())
        for h in habits:
            writer.writerow([h.action, h.streak_current, h.streak_total,
                             h.skip_count, h.remind_at or "", h.repeat_days or "", h.is_active])

    elif data_type == "tasks":
        writer = csv.writer(buf)
        writer.writerow(["Задача", "Дата", "Приоритет", "Выполнена", "Теги"])
        pmap = {1: "Высокий", 2: "Средний", 3: "Низкий"}
        tasks = list((await session.execute(
            select(Task).where(Task.user_id == user.id).order_by(Task.created_at.desc())
        )).scalars().all())
        for t in tasks:
            writer.writerow([t.action, t.due_date or "", pmap.get(t.priority, ""),
                             "Да" if t.is_done else "Нет", t.tags or ""])

    elif data_type == "goals":
        writer = csv.writer(buf)
        writer.writerow(["Цель", "Тип", "Дедлайн", "Достигнута", "Теги"])
        goals = list((await session.execute(
            select(Goal).where(Goal.user_id == user.id)
        )).scalars().all())
        for g in goals:
            writer.writerow([g.title, g.type, g.deadline or "",
                             "Да" if g.is_achieved else "Нет", g.tags or ""])

    else:  # full — все сразу
        writer = csv.writer(buf)
        writer.writerow(["Тип", "Название", "Дата/Дедлайн", "Статус", "Дополнительно"])
        habits = list((await session.execute(select(Habit).where(Habit.user_id == user.id))).scalars().all())
        tasks  = list((await session.execute(select(Task).where(Task.user_id == user.id))).scalars().all())
        goals  = list((await session.execute(select(Goal).where(Goal.user_id == user.id))).scalars().all())
        for h in habits:
            writer.writerow(["Привычка", h.action, h.remind_at or "",
                             "Активна" if h.is_active else "Архив", f"стрик {h.streak_current}д"])
        for t in tasks:
            writer.writerow(["Задача", t.action, t.due_date or "",
                             "Выполнена" if t.is_done else "Активна", ""])
        for g in goals:
            writer.writerow(["Цель", g.title, g.deadline or "",
                             "Достигнута" if g.is_achieved else "Активна", ""])

    # UTF-8 BOM для Excel
    return ("\ufeff" + buf.getvalue()).encode("utf-8")