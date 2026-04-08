"""
heatmap_service.py — Тепловая карта активности (GitHub-стиль)

Генерирует matplotlib-картинку: 52 недели × 7 дней.
Цвет клетки = количество выполненных привычек+задач за день.
"""
import io
from datetime import date as date_type, timedelta

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import DailyStats, User


COLORS = ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"]  # GitHub palette
MONTH_LABELS = ["Янв","Фев","Мар","Апр","Май","Июн","Июл","Авг","Сен","Окт","Ноя","Дек"]
DAY_LABELS   = ["Пн","","Ср","","Пт","","Вс"]


async def generate_heatmap(session: AsyncSession, user: User) -> io.BytesIO:
    today      = date_type.today()
    year_start = today - timedelta(days=364)

    # Загружаем статистику за год
    stats_r = await session.execute(
        select(DailyStats).where(
            DailyStats.user_id == user.id,
            DailyStats.date    >= year_start,
        )
    )
    stats = {s.date: s for s in stats_r.scalars()}

    # Строим матрицу: 53 недели × 7 дней
    # Начинаем с понедельника год назад
    start = year_start - timedelta(days=year_start.weekday())
    weeks, values = [], []

    d = start
    week_col = []
    month_positions = {}  # week_idx → month

    week_idx = 0
    while d <= today + timedelta(days=6):
        if d.weekday() == 0 and week_col:
            weeks.append(week_col)
            week_col = []
            week_idx += 1

        if year_start <= d <= today:
            s = stats.get(d)
            total = (s.completed_habits or 0) + (s.completed_tasks or 0) if s else 0
        else:
            total = -1  # вне диапазона

        week_col.append((d, total))

        # Запоминаем позицию месяца
        if d.day == 1 or d == year_start:
            month_positions[week_idx] = d.month - 1

        d += timedelta(days=1)

    if week_col:
        # Дополняем последнюю неделю
        while len(week_col) < 7:
            week_col.append((None, -1))
        weeks.append(week_col)

    # Нормализуем значения для цвета
    all_vals = [v for week in weeks for (_, v) in week if v >= 0]
    max_val  = max(all_vals) if all_vals else 1

    def color(val):
        if val < 0:  return "#f6f8fa"   # вне диапазона
        if val == 0: return COLORS[0]
        idx = min(4, 1 + int(val / max(1, max_val) * 3.5))
        return COLORS[idx]

    # ── Рисуем ──────────────────────────────────────────────
    n_weeks = len(weeks)
    fig_w   = max(14, n_weeks * 0.22 + 1.2)
    fig, ax = plt.subplots(figsize=(fig_w, 2.8))
    ax.set_facecolor("#ffffff")
    fig.patch.set_facecolor("#ffffff")

    cell = 0.85
    gap  = 0.12

    for wi, week in enumerate(weeks):
        for di, (day, val) in enumerate(week):
            x = wi * (cell + gap)
            y = (6 - di) * (cell + gap)
            rect = mpatches.FancyBboxPatch(
                (x, y), cell, cell,
                boxstyle="round,pad=0.05",
                facecolor=color(val),
                edgecolor="#d1d5da",
                linewidth=0.3,
            )
            ax.add_patch(rect)

    # Подписи дней
    for di, label in enumerate(DAY_LABELS):
        y = (6 - di) * (cell + gap) + cell / 2
        ax.text(-0.3, y, label, va="center", ha="right",
                fontsize=7, color="#586069", fontfamily="monospace")

    # Подписи месяцев
    for wi, month_idx in sorted(month_positions.items()):
        x = wi * (cell + gap)
        ax.text(x, 7.8, MONTH_LABELS[month_idx],
                fontsize=7.5, color="#586069", fontfamily="monospace")

    # Заголовок
    total_done  = sum(v for v in all_vals if v > 0)
    active_days = sum(1 for v in all_vals if v > 0)
    ax.set_title(
        f"📊 {user.name or 'Активность'}  •  "
        f"{active_days} активных дней  •  "
        f"{total_done} действий за год",
        fontsize=10, color="#24292e", pad=14, fontweight="bold",
    )

    # Легенда
    legend_x = n_weeks * (cell + gap) - 4
    ax.text(legend_x, -1.2, "Меньше", fontsize=7, color="#586069")
    for i, c in enumerate(COLORS):
        rect = mpatches.FancyBboxPatch(
            (legend_x + 3.5 + i * (cell + gap), -1.55), cell, cell,
            boxstyle="round,pad=0.05",
            facecolor=c, edgecolor="#d1d5da", linewidth=0.3,
        )
        ax.add_patch(rect)
    ax.text(legend_x + 3.5 + 5 * (cell + gap) + 0.2, -1.2, "Больше",
            fontsize=7, color="#586069")

    ax.set_xlim(-1, n_weeks * (cell + gap) + 0.5)
    ax.set_ylim(-2.2, 8.5)
    ax.axis("off")
    plt.tight_layout(pad=0.3)

    buf = io.BytesIO()
    plt.savefig(buf, format="png", dpi=80, bbox_inches="tight",
                facecolor="#ffffff")
    plt.close(fig)
    buf.seek(0)
    return buf