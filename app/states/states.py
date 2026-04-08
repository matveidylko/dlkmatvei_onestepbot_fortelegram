from aiogram.fsm.state import State, StatesGroup


class OnboardingStates(StatesGroup):
    choosing_purpose = State()   # "Зачем ты здесь?"
    choosing_style = State()     # Стиль общения


class GoalStates(StatesGroup):
    choosing_type    = State()
    entering_title   = State()
    entering_description = State()
    entering_deadline = State()
    entering_tags    = State()  # теги при создании цели

class FeedbackStates(StatesGroup):
    entering_text = State()     # отзыв пользователя


class HabitStates(StatesGroup):
    entering_action = State()
    entering_time = State()
    entering_duration = State()
    entering_repeat_days = State()


class TaskStates(StatesGroup):
    entering_action = State()
    entering_time = State()
    choosing_goal = State()


class EventStates(StatesGroup):
    entering_action = State()
    entering_time = State()
    entering_repeat_days = State()


class FocusStates(StatesGroup):
    choosing_habit  = State()
    in_progress     = State()
    entering_custom = State()  # ввод своего времени