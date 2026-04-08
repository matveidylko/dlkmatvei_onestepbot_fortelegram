"""
charts_service.py — Генерация графиков через matplotlib

Графики:
- week_habits_bar()   — бары выполнения привычек по дням недели
- month_heatmap()     — тепловая карта за месяц (GitHub-style)
- discipline_line()   — линейный график discipline score за 30 дней
- comparison_radar()  — сравнение недели с прошлой (бары)

Все функции возвращают io.BytesIO (PNG) — готово для отправки в Telegram.
"""
import io
from datetime import date as date_type, timedelta

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.gridspec as gridspec
import numpy as np

# ── Цвета OneStep ──────────────────────────────────────────────────────────
C_PRIMARY  = "#1A73E8"
C_GREEN    = "#0F9B58"
C_ORANGE   = "#E67E22"
C_RED      = "#E74C3C"
C_PURPLE   = "#8E44AD"
C_BG       = "#1E1E2E"   # тёмный фон
C_SURFACE  = "#2A2A3E"   # поверхность карточки
C_TEXT     = "#E0E0F0"   # основной текст
C_SUBTEXT  = "#9090A0"   # вторичный текст
C_GRID     = "#3A3A5E"   # линии сетки

DAYS_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def _apply_dark_style(fig, axes):
    """Применяет тёмную тему ко всем осям."""
    fig.patch.set_facecolor(C_BG)
    for ax in (axes if isinstance(axes, (list, np.ndarray)) else [axes]):
        ax.set_facecolor(C_SURFACE)
        ax.tick_params(colors=C_TEXT, labelsize=9)
        ax.xaxis.label.set_color(C_TEXT)
        ax.yaxis.label.set_color(C_TEXT)
        ax.title.set_color(C_TEXT)
        for spine in ax.spines.values():
            spine.set_edgecolor(C_GRID)
        ax.grid(axis="y", color=C_GRID, linewidth=0.5, alpha=0.7)
        ax.set_axisbelow(True)


def _to_buf(fig, dpi: int = 130) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight",
                facecolor=C_BG, edgecolor="none")
    buf.seek(0)
    plt.close(fig)
    return buf


# ── 1. Неделя: бары по дням ───────────────────────────────────────────────────

def week_habits_bar(
    values: list[int],         # 7 значений — % выполнения по дням (пн..вс)
    today_idx: int,            # индекс сегодняшнего дня (0–6)
    username: str = "",
) -> io.BytesIO:
    """
    Вертикальные бары: % выполнения привычек за каждый день недели.
    Сегодняшний день выделен ярким цветом.
    """
    fig, ax = plt.subplots(figsize=(7, 3.5))
    _apply_dark_style(fig, ax)

    colors = []
    for i, v in enumerate(values):
        if i == today_idx:
            colors.append(C_PRIMARY)
        elif v >= 80:
            colors.append(C_GREEN)
        elif v >= 50:
            colors.append(C_ORANGE)
        elif v > 0:
            colors.append(C_RED)
        else:
            colors.append(C_GRID)

    bars = ax.bar(DAYS_RU, values, color=colors, width=0.6, zorder=3)

    # Подписи значений над барами
    for bar, val in zip(bars, values):
        if val > 0:
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 1.5,
                f"{val}%",
                ha="center", va="bottom",
                color=C_TEXT, fontsize=8, fontweight="bold"
            )

    ax.set_ylim(0, 115)
    ax.set_ylabel("Выполнение %", color=C_SUBTEXT, fontsize=9)
    ax.set_title(
        f"Неделя — привычки по дням{' · ' + username if username else ''}",
        color=C_TEXT, fontsize=11, fontweight="bold", pad=10
    )
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{int(x)}%"))

    # Легенда
    patches = [
        mpatches.Patch(color=C_GREEN,   label="≥ 80%"),
        mpatches.Patch(color=C_ORANGE,  label="50–79%"),
        mpatches.Patch(color=C_RED,     label="< 50%"),
        mpatches.Patch(color=C_PRIMARY, label="Сегодня"),
    ]
    ax.legend(handles=patches, loc="upper left", framealpha=0.2,
              facecolor=C_SURFACE, edgecolor=C_GRID,
              labelcolor=C_TEXT, fontsize=7)

    fig.tight_layout()
    return _to_buf(fig)


# ── 2. Месяц: тепловая карта (heatmap) ───────────────────────────────────────

def month_heatmap(
    daily_pcts: dict[date_type, int],   # {date: %} за текущий месяц
    month: date_type,
    username: str = "",
) -> io.BytesIO:
    """
    GitHub-style heatmap: клетки по дням месяца, цвет = % выполнения.
    """
    import calendar

    year, mon = month.year, month.month
    cal = calendar.monthcalendar(year, mon)  # список недель, 0 = нет дня

    rows = len(cal)
    fig, ax = plt.subplots(figsize=(7, rows * 0.75 + 1.2))
    _apply_dark_style(fig, ax)
    ax.set_facecolor(C_BG)
    ax.grid(False)

    cell_w, cell_h = 1.0, 0.85
    today = date_type.today()

    for week_idx, week in enumerate(cal):
        for day_idx, day_num in enumerate(week):
            if day_num == 0:
                continue
            d = date_type(year, mon, day_num)
            pct = daily_pcts.get(d, 0)

            # Цвет клетки
            if d > today:
                fc = C_GRID
                alpha = 0.3
            elif pct >= 80:
                fc = C_GREEN;  alpha = 0.9
            elif pct >= 50:
                fc = C_ORANGE; alpha = 0.9
            elif pct > 0:
                fc = C_RED;    alpha = 0.7
            else:
                fc = C_SURFACE; alpha = 1.0

            x = day_idx * cell_w
            y = (rows - 1 - week_idx) * cell_h

            # Рисуем клетку
            rect = mpatches.FancyBboxPatch(
                (x + 0.05, y + 0.05),
                cell_w - 0.1, cell_h - 0.1,
                boxstyle="round,pad=0.05",
                facecolor=fc, alpha=alpha,
                edgecolor=C_PRIMARY if d == today else "none",
                linewidth=1.5 if d == today else 0,
            )
            ax.add_patch(rect)

            # Число дня
            ax.text(x + cell_w / 2, y + cell_h / 2 + 0.12, str(day_num),
                    ha="center", va="center",
                    color=C_TEXT, fontsize=9, fontweight="bold")

            # Процент (маленький)
            if pct > 0 and d <= today:
                ax.text(x + cell_w / 2, y + cell_h / 2 - 0.15, f"{pct}%",
                        ha="center", va="center",
                        color=C_TEXT, fontsize=6.5, alpha=0.85)

    # Заголовки дней недели
    for i, d in enumerate(DAYS_RU):
        ax.text(i * cell_w + cell_w / 2, rows * cell_h + 0.1, d,
                ha="center", va="bottom",
                color=C_SUBTEXT, fontsize=9)

    ax.set_xlim(0, 7 * cell_w)
    ax.set_ylim(-0.2, rows * cell_h + 0.4)
    ax.set_aspect("equal")
    ax.axis("off")

    month_name = month.strftime("%B %Y")
    ax.set_title(
        f"{month_name} — тепловая карта{' · ' + username if username else ''}",
        color=C_TEXT, fontsize=11, fontweight="bold", pad=8
    )

    patches = [
        mpatches.Patch(color=C_GREEN,   label="≥ 80%"),
        mpatches.Patch(color=C_ORANGE,  label="50–79%"),
        mpatches.Patch(color=C_RED,     label="< 50%"),
        mpatches.Patch(color=C_SURFACE, label="0%"),
    ]
    ax.legend(handles=patches, loc="lower right", framealpha=0.2,
              facecolor=C_BG, edgecolor=C_GRID,
              labelcolor=C_TEXT, fontsize=7.5, ncol=2)

    fig.tight_layout()
    return _to_buf(fig)


# ── 3. Discipline score — линейный за 30 дней ─────────────────────────────────

def discipline_line(
    scores: list[tuple[date_type, int]],   # [(date, score), ...]
    current_score: int,
    username: str = "",
) -> io.BytesIO:
    """
    Линейный график discipline score за последние 30 дней.
    Градиентная заливка под линией.
    """
    if not scores:
        scores = [(date_type.today(), current_score)]

    dates  = [s[0] for s in scores]
    values = [s[1] for s in scores]
    xs     = list(range(len(dates)))

    fig, ax = plt.subplots(figsize=(7, 3.2))
    _apply_dark_style(fig, ax)

    # Линия
    ax.plot(xs, values, color=C_PRIMARY, linewidth=2.5, zorder=3)

    # Заливка под линией
    ax.fill_between(xs, values, alpha=0.18, color=C_PRIMARY)

    # Горизонтальные зоны
    ax.axhspan(80, 100, alpha=0.06, color=C_GREEN)
    ax.axhspan(50,  80, alpha=0.04, color=C_ORANGE)
    ax.axhspan(0,   50, alpha=0.04, color=C_RED)

    ax.axhline(50,  color=C_RED,    linewidth=0.5, linestyle="--", alpha=0.4)
    ax.axhline(80,  color=C_GREEN,  linewidth=0.5, linestyle="--", alpha=0.4)

    # Подпись последней точки
    ax.scatter([xs[-1]], [values[-1]], color=C_PRIMARY, s=60, zorder=5)
    ax.text(xs[-1] - 0.5, values[-1] + 3, f"{values[-1]}",
            color=C_TEXT, fontsize=9, fontweight="bold")

    # Подписи по оси X: каждые 7 дней
    step = max(len(xs) // 5, 1)
    tick_xs    = xs[::step]
    tick_dates = [dates[i].strftime("%d.%m") for i in range(0, len(dates), step)]
    ax.set_xticks(tick_xs)
    ax.set_xticklabels(tick_dates, rotation=0, fontsize=8)

    ax.set_ylim(0, 105)
    ax.set_ylabel("Score", color=C_SUBTEXT, fontsize=9)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{int(x)}"))
    ax.set_title(
        f"Discipline Score — 30 дней{' · ' + username if username else ''}",
        color=C_TEXT, fontsize=11, fontweight="bold", pad=10
    )

    # Зоны-метки справа
    ax.text(len(xs) + 0.3, 90, "Топ",    color=C_GREEN,  fontsize=7.5, va="center")
    ax.text(len(xs) + 0.3, 65, "Хорошо", color=C_ORANGE, fontsize=7.5, va="center")
    ax.text(len(xs) + 0.3, 25, "Расти",  color=C_RED,    fontsize=7.5, va="center")
    ax.set_xlim(-0.5, len(xs) + 1.5)

    fig.tight_layout()
    return _to_buf(fig)


# ── 4. Сравнение недели с прошлой ─────────────────────────────────────────────

def week_comparison_bars(
    curr_pct: int, prev_pct: int,
    curr_tasks: int, prev_tasks: int,
    curr_focus: int, prev_focus: int,
    username: str = "",
) -> io.BytesIO:
    """
    Горизонтальные бары: текущая неделя vs прошлая по 3 метрикам.
    """
    fig, axes = plt.subplots(1, 3, figsize=(8, 3.2))
    _apply_dark_style(fig, axes)

    groups = [
        ("Привычки\n%",   curr_pct,   prev_pct,   100),
        ("Задачи",        curr_tasks,  prev_tasks,  max(curr_tasks, prev_tasks, 1) * 1.3),
        ("Фокус\n(мин)",  curr_focus,  prev_focus,  max(curr_focus, prev_focus, 1) * 1.3),
    ]

    for ax, (label, curr, prev, max_val) in zip(axes, groups):
        y     = [1, 0]
        vals  = [curr, prev]
        cols  = [C_PRIMARY, C_SUBTEXT]
        lbls  = ["Эта", "Прошлая"]

        bars = ax.barh(y, vals, color=cols, height=0.5, zorder=3)
        ax.set_xlim(0, max_val)
        ax.set_yticks(y)
        ax.set_yticklabels(lbls, fontsize=9)
        ax.set_title(label, color=C_TEXT, fontsize=9, fontweight="bold")
        ax.grid(axis="x", color=C_GRID, linewidth=0.5, alpha=0.7)
        ax.grid(axis="y", visible=False)

        for bar, val in zip(bars, vals):
            ax.text(
                bar.get_width() + max_val * 0.02,
                bar.get_y() + bar.get_height() / 2,
                str(val) + ("%" if "%" in label else ""),
                va="center", color=C_TEXT, fontsize=8.5, fontweight="bold"
            )

        # Стрелка тренда
        if curr > prev:
            ax.set_title(label + " ▲", color=C_GREEN, fontsize=9, fontweight="bold")
        elif curr < prev:
            ax.set_title(label + " ▼", color=C_RED, fontsize=9, fontweight="bold")

    fig.suptitle(
        f"Эта неделя vs прошлая{' · ' + username if username else ''}",
        color=C_TEXT, fontsize=11, fontweight="bold", y=1.02
    )
    fig.tight_layout()
    return _to_buf(fig)


# ── 5. Комбо-карточка «Сегодня» ──────────────────────────────────────────────

def today_summary_card(
    habits_done: int, habits_total: int,
    tasks_done: int,
    focus_min: int,
    disc_score: int,
    username: str = "",
) -> io.BytesIO:
    """
    4 круговых индикатора на одной картинке: привычки / задачи / фокус / discipline.
    """
    fig, axes = plt.subplots(1, 4, figsize=(8, 3))
    _apply_dark_style(fig, axes)

    def _donut(ax, value, max_val, label, color, fmt=None):
        pct = min(value / max_val, 1.0) if max_val > 0 else 0
        sizes  = [pct, 1 - pct]
        colors = [color, C_GRID]
        wedges, _ = ax.pie(
            sizes, colors=colors, startangle=90,
            wedgeprops=dict(width=0.38, edgecolor=C_BG, linewidth=2),
            counterclock=False,
        )
        display = fmt(value) if fmt else str(value)
        ax.text(0, 0.08, display, ha="center", va="center",
                color=C_TEXT, fontsize=14, fontweight="bold")
        ax.text(0, -0.22, label, ha="center", va="center",
                color=C_SUBTEXT, fontsize=8)
        ax.set_facecolor(C_SURFACE)

    # Привычки
    _donut(axes[0], habits_done, max(habits_total, 1), "Привычки", C_GREEN,
           fmt=lambda v: f"{v}/{habits_total}")
    # Задачи
    _donut(axes[1], tasks_done, max(tasks_done + 1, 5), "Задачи", C_PRIMARY)
    # Фокус
    _donut(axes[2], min(focus_min, 120), 120, "Фокус", C_ORANGE,
           fmt=lambda v: f"{focus_min}м")
    # Discipline
    _donut(axes[3], disc_score, 100, "Discipline", C_PURPLE,
           fmt=lambda v: f"{v}")

    fig.suptitle(
        f"Сегодня{' · ' + username if username else ''}",
        color=C_TEXT, fontsize=11, fontweight="bold", y=1.02
    )
    fig.tight_layout()
    return _to_buf(fig)