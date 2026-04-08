from datetime import date as date_type, datetime
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class UserStyle(str, PyEnum):
    soft      = "soft"
    neutral   = "neutral"
    hard      = "hard"
    hard_plus = "hard_plus"  # 18+ только для Premium


class User(Base):
    __tablename__ = "users"

    id             : Mapped[int]           = mapped_column(Integer, primary_key=True)
    telegram_id    : Mapped[int]           = mapped_column(Integer, unique=True, index=True)
    username       : Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    name           : Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    purpose        : Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    style          : Mapped[UserStyle]     = mapped_column(default=UserStyle.neutral)
    timezone       : Mapped[Optional[str]] = mapped_column(String(16), nullable=True, default="utc3")
    language       : Mapped[str]           = mapped_column(String(4), default="ru")
    adult_mode     : Mapped[bool]          = mapped_column(Boolean, default=False)
    subscription_status: Mapped[str]       = mapped_column(String(16), default="free")
    discipline_score   : Mapped[int]       = mapped_column(Integer, default=50)
    resistance_level   : Mapped[int]       = mapped_column(Integer, default=0)
    stress_level       : Mapped[int]       = mapped_column(Integer, default=0)
    # ── Геймификация ─────────────────────────────────────────
    xp                 : Mapped[int]       = mapped_column(Integer, default=0)
    level              : Mapped[int]       = mapped_column(Integer, default=1)
    league             : Mapped[str]       = mapped_column(String(16), default="bronze")
    season_xp          : Mapped[int]       = mapped_column(Integer, default=0)
    referral_code      : Mapped[Optional[str]] = mapped_column(String(16), nullable=True, unique=True)
    referred_by        : Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at         : Mapped[datetime]      = mapped_column(DateTime, server_default=func.now())

    # ── Настройки уведомлений ────────────────────────────────────────────────
    notify_daily_report  : Mapped[bool] = mapped_column(Boolean, default=True)   # итог дня 20:00
    notify_morning       : Mapped[bool] = mapped_column(Boolean, default=True)   # брифинг 08:00
    notify_weekly        : Mapped[bool] = mapped_column(Boolean, default=True)   # итог недели вс
    notify_smart_push    : Mapped[bool] = mapped_column(Boolean, default=True)   # умные пуши при пропуске
    notify_deadline_warn : Mapped[bool] = mapped_column(Boolean, default=True)   # предупреждение о дедлайне
    custom_morning_time  : Mapped[Optional[str]] = mapped_column(String(5), nullable=True)  # "08:00" или None=дефолт
    # ── ДНК продуктивности ───────────────────────────────────
    archetype            : Mapped[Optional[str]] = mapped_column(String(16), nullable=True)   # lark/owl/sprinter/marathon
    peak_hours           : Mapped[Optional[str]] = mapped_column(String(32), nullable=True)   # "09,10,11"
    dna_computed_at      : Mapped[Optional[date_type]] = mapped_column(Date, nullable=True)
    # ── Социальный профиль ────────────────────────────────────
    is_public            : Mapped[bool]          = mapped_column(Boolean, default=False)
    public_handle        : Mapped[Optional[str]] = mapped_column(String(32), nullable=True, unique=True)

    goals    : Mapped[list["Goal"]]    = relationship(back_populates="user")
    habits   : Mapped[list["Habit"]]   = relationship(back_populates="user")
    tasks    : Mapped[list["Task"]]    = relationship(back_populates="user")
    events   : Mapped[list["Event"]]   = relationship(back_populates="user")


class Goal(Base):
    __tablename__ = "goals"

    id          : Mapped[int]           = mapped_column(Integer, primary_key=True)
    user_id     : Mapped[int]           = mapped_column(ForeignKey("users.id"))
    title       : Mapped[str]           = mapped_column(String(256))
    description : Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    type        : Mapped[str]           = mapped_column(String(16), default="local")
    deadline    : Mapped[Optional[date_type]] = mapped_column(Date, nullable=True)
    is_achieved : Mapped[bool]          = mapped_column(Boolean, default=False)
    progress    : Mapped[int]           = mapped_column(Integer, default=0)   # 0–100%
    tags        : Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    is_active   : Mapped[bool]          = mapped_column(Boolean, default=True)
    created_at  : Mapped[datetime]      = mapped_column(DateTime, server_default=func.now())

    user : Mapped["User"] = relationship(back_populates="goals")


class Habit(Base):
    __tablename__ = "habits"

    id               : Mapped[int]           = mapped_column(Integer, primary_key=True)
    user_id          : Mapped[int]           = mapped_column(ForeignKey("users.id"))
    action           : Mapped[str]           = mapped_column(String(256))
    remind_at        : Mapped[Optional[str]] = mapped_column(String(5), nullable=True)
    duration_minutes : Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    repeat_days      : Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    streak_current   : Mapped[int]           = mapped_column(Integer, default=0)
    streak_total     : Mapped[int]           = mapped_column(Integer, default=0)
    skip_count       : Mapped[int]           = mapped_column(Integer, default=0)
    ai_tip           : Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tags             : Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    freeze_count     : Mapped[int]           = mapped_column(Integer, default=0)   # заморозок использовано за неделю
    freeze_last_week : Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # номер недели последней заморозки
    is_active        : Mapped[bool]          = mapped_column(Boolean, default=True)
    created_at       : Mapped[datetime]      = mapped_column(DateTime, server_default=func.now())

    user : Mapped["User"]       = relationship(back_populates="habits")
    logs : Mapped[list["HabitLog"]] = relationship(back_populates="habit")


class HabitLog(Base):
    __tablename__ = "habit_logs"

    id        : Mapped[int]       = mapped_column(Integer, primary_key=True)
    habit_id  : Mapped[int]       = mapped_column(ForeignKey("habits.id"))
    date      : Mapped[date_type] = mapped_column(Date)
    completed : Mapped[bool]      = mapped_column(Boolean, default=True)

    habit : Mapped["Habit"] = relationship(back_populates="logs")


class Task(Base):
    __tablename__ = "tasks"

    id         : Mapped[int]           = mapped_column(Integer, primary_key=True)
    user_id    : Mapped[int]           = mapped_column(ForeignKey("users.id"))
    goal_id    : Mapped[Optional[int]] = mapped_column(ForeignKey("goals.id"), nullable=True)
    action     : Mapped[str]           = mapped_column(String(256))
    due_date   : Mapped[Optional[date_type]] = mapped_column(Date, nullable=True)
    remind_at  : Mapped[Optional[str]] = mapped_column(String(5), nullable=True)
    priority   : Mapped[int]           = mapped_column(Integer, default=2)  # 1=high 2=medium 3=low
    tags       : Mapped[Optional[str]] = mapped_column(String(256), nullable=True)  # "work,health"
    is_done       : Mapped[bool]          = mapped_column(Boolean, default=False)
    # ── Повторяющиеся задачи ──────────────────────────────────────────────────
    recurring     : Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # daily/weekly/monthly/None
    repeat_days   : Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # "mon,wed,fri"
    parent_task_id: Mapped[Optional[int]] = mapped_column(ForeignKey("tasks.id"), nullable=True)
    created_at    : Mapped[datetime]      = mapped_column(DateTime, server_default=func.now())

    subtasks   : Mapped[list["Subtask"]] = relationship(back_populates="task", cascade="all, delete")

    user : Mapped["User"] = relationship(back_populates="tasks")


class Event(Base):
    __tablename__ = "events"

    id          : Mapped[int]           = mapped_column(Integer, primary_key=True)
    user_id     : Mapped[int]           = mapped_column(ForeignKey("users.id"))
    action      : Mapped[str]           = mapped_column(String(256))
    event_date  : Mapped[Optional[date_type]] = mapped_column(Date, nullable=True)
    event_time  : Mapped[Optional[str]] = mapped_column(String(5), nullable=True)
    remind_before: Mapped[Optional[int]]= mapped_column(Integer, nullable=True, default=15)
    remind_at   : Mapped[Optional[str]] = mapped_column(String(5), nullable=True)
    repeat_days : Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    repeat_freq : Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # daily/weekly/monthly/yearly/every_other
    is_active   : Mapped[bool]          = mapped_column(Boolean, default=True)
    created_at  : Mapped[datetime]      = mapped_column(DateTime, server_default=func.now())

    user : Mapped["User"] = relationship(back_populates="events")


class FocusSession(Base):
    __tablename__ = "focus_sessions"

    id               : Mapped[int]           = mapped_column(Integer, primary_key=True)
    user_id          : Mapped[int]           = mapped_column(ForeignKey("users.id"))
    goal_id          : Mapped[Optional[int]] = mapped_column(ForeignKey("goals.id"), nullable=True)
    pomodoro_count   : Mapped[int]           = mapped_column(Integer, default=0)   # кол-во помидоров
    duration_minutes : Mapped[int]           = mapped_column(Integer, default=25)
    completed        : Mapped[bool]          = mapped_column(Boolean, default=False)
    timestamp        : Mapped[datetime]      = mapped_column(DateTime, server_default=func.now())


class DailyStats(Base):
    __tablename__ = "daily_stats"

    id               : Mapped[int]       = mapped_column(Integer, primary_key=True)
    user_id          : Mapped[int]       = mapped_column(ForeignKey("users.id"))
    date             : Mapped[date_type] = mapped_column(Date)
    completed_habits : Mapped[int]       = mapped_column(Integer, default=0)
    skipped_habits   : Mapped[int]       = mapped_column(Integer, default=0)
    completed_tasks  : Mapped[int]       = mapped_column(Integer, default=0)
    skipped_tasks    : Mapped[int]       = mapped_column(Integer, default=0)
    focus_minutes    : Mapped[int]       = mapped_column(Integer, default=0)


class MessageHistory(Base):
    __tablename__ = "message_history"

    id         : Mapped[int]           = mapped_column(Integer, primary_key=True)
    user_id    : Mapped[int]           = mapped_column(ForeignKey("users.id"))
    role       : Mapped[str]           = mapped_column(String(16))   # user | assistant | summary
    content    : Mapped[str]           = mapped_column(Text)
    session_id : Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # UUID сессии
    timestamp  : Mapped[datetime]      = mapped_column(DateTime, server_default=func.now())



class Subtask(Base):
    __tablename__ = "subtasks"

    id         : Mapped[int]  = mapped_column(Integer, primary_key=True)
    task_id    : Mapped[int]  = mapped_column(ForeignKey("tasks.id"))
    action     : Mapped[str]  = mapped_column(String(256))
    is_done    : Mapped[bool] = mapped_column(Boolean, default=False)
    created_at : Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    task : Mapped["Task"] = relationship(back_populates="subtasks")



class Achievement(Base):
    __tablename__ = "achievements"

    id          : Mapped[int]      = mapped_column(Integer, primary_key=True)
    user_id     : Mapped[int]      = mapped_column(ForeignKey("users.id"))
    code        : Mapped[str]      = mapped_column(String(64))   # "streak_7", "tasks_10" etc
    unlocked_at : Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Referral(Base):
    __tablename__ = "referrals"

    id           : Mapped[int]      = mapped_column(Integer, primary_key=True)
    referrer_id  : Mapped[int]      = mapped_column(ForeignKey("users.id"))
    referred_id  : Mapped[int]      = mapped_column(ForeignKey("users.id"))
    bonus_given  : Mapped[bool]     = mapped_column(Boolean, default=False)
    created_at   : Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

# ─── Buddy System ─────────────────────────────────────────────────────────────

class BuddyStatus(str, PyEnum):
    pending  = "pending"   # запрос отправлен, ждём подтверждения
    active   = "active"    # пара активна
    declined = "declined"  # отклонён
    ended    = "ended"     # завершена


class BuddyPair(Base):
    """Пара пользователей — взаимная ответственность."""
    __tablename__ = "buddy_pairs"

    id           : Mapped[int]        = mapped_column(Integer, primary_key=True)
    requester_id : Mapped[int]        = mapped_column(ForeignKey("users.id"))   # кто пригласил
    partner_id   : Mapped[int]        = mapped_column(ForeignKey("users.id"))   # кого пригласили
    status       : Mapped[BuddyStatus]= mapped_column(default=BuddyStatus.pending)
    created_at   : Mapped[datetime]   = mapped_column(DateTime, server_default=func.now())
    accepted_at  : Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ended_at     : Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class BuddyChallenge(Base):
    """Совместный вызов двух пользователей."""
    __tablename__ = "buddy_challenges"

    id          : Mapped[int]           = mapped_column(Integer, primary_key=True)
    pair_id     : Mapped[int]           = mapped_column(ForeignKey("buddy_pairs.id"))
    title       : Mapped[str]           = mapped_column(String(256))
    description : Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    days        : Mapped[int]           = mapped_column(Integer, default=7)   # продолжительность
    start_date  : Mapped[date_type]     = mapped_column(Date)
    end_date    : Mapped[date_type]     = mapped_column(Date)
    is_active   : Mapped[bool]          = mapped_column(Boolean, default=True)
    created_by  : Mapped[int]           = mapped_column(ForeignKey("users.id"))
    created_at  : Mapped[datetime]      = mapped_column(DateTime, server_default=func.now())


class BuddyChallengeLog(Base):
    """Отметка выполнения вызова за день."""
    __tablename__ = "buddy_challenge_logs"

    id           : Mapped[int]       = mapped_column(Integer, primary_key=True)
    challenge_id : Mapped[int]       = mapped_column(ForeignKey("buddy_challenges.id"))
    user_id      : Mapped[int]       = mapped_column(ForeignKey("users.id"))
    date         : Mapped[date_type] = mapped_column(Date)
    completed    : Mapped[bool]      = mapped_column(Boolean, default=False)
    note         : Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    created_at   : Mapped[datetime]  = mapped_column(DateTime, server_default=func.now())

# ─── Трекер настроения ────────────────────────────────────────────────────────

class MoodLog(Base):
    """Ежедневная оценка настроения пользователя."""
    __tablename__ = "mood_logs"

    id         : Mapped[int]       = mapped_column(Integer, primary_key=True)
    user_id    : Mapped[int]       = mapped_column(ForeignKey("users.id"))
    date       : Mapped[date_type] = mapped_column(Date)
    mood       : Mapped[int]       = mapped_column(Integer)          # 1–5
    note       : Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    created_at : Mapped[datetime]  = mapped_column(DateTime, server_default=func.now())


# ─── Дневник ──────────────────────────────────────────────────────────────────

class DailyNote(Base):
    """Свободная заметка пользователя к конкретному дню."""
    __tablename__ = "daily_notes"

    id         : Mapped[int]       = mapped_column(Integer, primary_key=True)
    user_id    : Mapped[int]       = mapped_column(ForeignKey("users.id"))
    date       : Mapped[date_type] = mapped_column(Date)
    text       : Mapped[str]       = mapped_column(Text)
    created_at : Mapped[datetime]  = mapped_column(DateTime, server_default=func.now())
    updated_at : Mapped[datetime]  = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

class SeasonChallenge(Base):
    """Сезонный челлендж — 30-дневное испытание с прогрессом."""
    __tablename__ = "season_challenges"

    id          : Mapped[int]            = mapped_column(Integer, primary_key=True)
    user_id     : Mapped[int]            = mapped_column(ForeignKey("users.id"), index=True)
    season      : Mapped[str]            = mapped_column(String(16))   # "2025_Q1"
    template_id : Mapped[str]            = mapped_column(String(64))   # "challenge_streak_30"
    title       : Mapped[str]            = mapped_column(String(128))
    target      : Mapped[int]            = mapped_column(Integer)       # target value
    current     : Mapped[int]            = mapped_column(Integer, default=0)
    is_done     : Mapped[bool]           = mapped_column(Boolean, default=False)
    xp_reward   : Mapped[int]            = mapped_column(Integer, default=100)
    started_at  : Mapped[datetime]       = mapped_column(DateTime, server_default=func.now())
    deadline    : Mapped[Optional[date_type]] = mapped_column(Date, nullable=True)


class CoachPlan(Base):
    """ИИ-коуч: персональный план развития на неделю."""
    __tablename__ = "coach_plans"

    id          : Mapped[int]      = mapped_column(Integer, primary_key=True)
    user_id     : Mapped[int]      = mapped_column(ForeignKey("users.id"), index=True)
    week_start  : Mapped[date_type] = mapped_column(Date)
    plan_text   : Mapped[str]      = mapped_column(Text)
    focus_area  : Mapped[str]      = mapped_column(String(64), nullable=True)  # "habits", "goals", "balance"
    created_at  : Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    is_active   : Mapped[bool]     = mapped_column(Boolean, default=True)

class BetStatus(str, PyEnum):
    active    = "active"     # идёт сейчас
    won       = "won"        # выиграл
    lost      = "lost"       # проиграл → донат
    cancelled = "cancelled"  # отменена


class Bet(Base):
    """Ставка на выполнение привычки."""
    __tablename__ = "bets"

    id          : Mapped[int]        = mapped_column(Integer, primary_key=True)
    user_id     : Mapped[int]        = mapped_column(ForeignKey("users.id"), index=True)
    habit_id    : Mapped[int]        = mapped_column(ForeignKey("habits.id"))
    amount_stars: Mapped[int]        = mapped_column(Integer)           # Stars поставлено
    days_target : Mapped[int]        = mapped_column(Integer, default=7) # сколько дней подряд
    days_done   : Mapped[int]        = mapped_column(Integer, default=0) # выполнено
    charity     : Mapped[str]        = mapped_column(String(128))        # куда донат
    status      : Mapped[BetStatus]  = mapped_column(default=BetStatus.active)
    started_at  : Mapped[date_type]  = mapped_column(Date)
    deadline    : Mapped[date_type]  = mapped_column(Date)
    tx_id       : Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # Stars transaction
    created_at  : Mapped[datetime]   = mapped_column(DateTime, server_default=func.now())

class PublicChallenge(Base):
    """Публичный челлендж созданный пользователем."""
    __tablename__ = "public_challenges"

    id          : Mapped[int]            = mapped_column(Integer, primary_key=True)
    creator_id  : Mapped[int]            = mapped_column(ForeignKey("users.id"), index=True)
    title       : Mapped[str]            = mapped_column(String(80))
    description : Mapped[Optional[str]]  = mapped_column(String(300), nullable=True)
    emoji       : Mapped[str]            = mapped_column(String(8), default="🎯")
    metric      : Mapped[str]            = mapped_column(String(16), default="days")   # days/count/minutes
    target      : Mapped[int]            = mapped_column(Integer, default=21)
    days_total  : Mapped[int]            = mapped_column(Integer, default=21)
    is_public   : Mapped[bool]           = mapped_column(Boolean, default=True)
    invite_code : Mapped[str]            = mapped_column(String(16), unique=True, index=True)
    starts_at   : Mapped[date_type]      = mapped_column(Date)
    ends_at     : Mapped[date_type]      = mapped_column(Date)
    created_at  : Mapped[datetime]       = mapped_column(DateTime, server_default=func.now())
    participant_count: Mapped[int]       = mapped_column(Integer, default=0)


class ChallengeParticipant(Base):
    """Участник публичного челленджа."""
    __tablename__ = "challenge_participants"

    id           : Mapped[int]  = mapped_column(Integer, primary_key=True)
    challenge_id : Mapped[int]  = mapped_column(ForeignKey("public_challenges.id"), index=True)
    user_id      : Mapped[int]  = mapped_column(ForeignKey("users.id"), index=True)
    habit_id     : Mapped[Optional[int]] = mapped_column(ForeignKey("habits.id"), nullable=True)
    progress     : Mapped[int]  = mapped_column(Integer, default=0)
    is_done      : Mapped[bool] = mapped_column(Boolean, default=False)
    joined_at    : Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AIMessage(Base):
    """История сообщений ИИ-диалога."""
    __tablename__ = "ai_messages"

    id         : Mapped[int]      = mapped_column(Integer, primary_key=True)
    user_id    : Mapped[int]      = mapped_column(ForeignKey("users.id"), index=True)
    role       : Mapped[str]      = mapped_column(String(16))   # user / assistant
    content    : Mapped[str]      = mapped_column(Text)
    tokens     : Mapped[int]      = mapped_column(Integer, default=0)
    created_at : Mapped[datetime] = mapped_column(DateTime, server_default=func.now())