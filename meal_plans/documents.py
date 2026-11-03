"""Meal plan documents stored in MongoDB.

A plan belongs to one user and covers Monday through Sunday.
Days and meals stay embedded. A new plan starts with no meals.
"""

from datetime import date, datetime, timedelta, timezone

MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)

FULL_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

SUGGESTED_PLAN_NAME = "My Weekly Plan"

ACTIVE = "active"
ARCHIVED = "archived"
STATUSES = (ACTIVE, ARCHIVED)
DAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)


def utc_now():
    return datetime.now(timezone.utc)


def monday_of(day: date) -> date:
    """Return the Monday of the week that contains day."""
    return day - timedelta(days=day.weekday())


def as_utc_midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)


def date_from_stored(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _week_range(start: date, months, *, spaced: bool = False) -> str:
    end = start + timedelta(days=6)
    dash = " – " if spaced else "–"
    start_label = f"{months[start.month - 1]} {start.day}"
    if start.year == end.year and start.month == end.month:
        return f"{start_label}{dash}{end.day}, {start.year}"
    end_label = f"{months[end.month - 1]} {end.day}"
    if start.year == end.year:
        return f"{start_label}{dash}{end_label}, {start.year}"
    return f"{start_label}, {start.year}{dash}{end_label}, {end.year}"


def format_week_range(start: date) -> str:
    return _week_range(start, MONTHS, spaced=True)


def format_week_period(start: date, *, spaced: bool = False) -> str:
    """Full period, such as October 19–25, 2026."""
    return _week_range(monday_of(start), FULL_MONTHS, spaced=spaced)


def format_day_label(day: date) -> str:
    return f"{MONTHS[day.month - 1]} {day.day}"


MEAL_TYPES = ("breakfast", "lunch", "dinner", "snack")
MEAL_LABELS = {
    "breakfast": "Breakfast",
    "lunch": "Lunch",
    "dinner": "Dinner",
    "snack": "Snack",
}


def planned_meal_count(plan: dict) -> int:
    total = 0
    for day in plan.get("days") or []:
        total += len(day.get("meals") or [])
    return total


def servings_label(servings) -> str:
    try:
        count = int(servings)
    except (TypeError, ValueError):
        return ""
    if count == 1:
        return "1 serving"
    return f"{count} servings"


def week_board(plan: dict, recipe_names: dict | None = None) -> list[dict]:
    """Monday-to-Sunday rows. Days without recipes stay empty."""
    names = recipe_names or {}
    start = date_from_stored(plan.get("start_date"))
    if start is None:
        return []
    start = monday_of(start)
    meals_by_date = {}
    for day in plan.get("days") or []:
        current = date_from_stored(day.get("date"))
        if current is not None:
            meals_by_date[current] = day.get("meals") or []
    board = []
    for offset, name in enumerate(DAY_NAMES):
        current = start + timedelta(days=offset)
        meals = []
        for index, meal in enumerate(meals_by_date.get(current, [])):
            recipe_id = meal.get("recipe_id")
            meal_type = meal.get("meal_type") or ""
            meals.append(
                {
                    "index": index,
                    "meal_type": meal_type,
                    "meal_label": MEAL_LABELS.get(meal_type, meal_type.replace("_", " ").title()),
                    "servings": meal.get("servings"),
                    "servings_label": servings_label(meal.get("servings")),
                    "recipe_id": str(recipe_id) if recipe_id is not None else "",
                    "recipe_name": names.get(recipe_id, "Recipe unavailable"),
                }
            )
        board.append(
            {
                "name": name,
                "date": current.isoformat(),
                "date_label": format_day_label(current),
                "date_long": f"{name}, {FULL_MONTHS[current.month - 1]} {current.day}",
                "meals": meals,
            }
        )
    return board


def week_dates(plan: dict) -> list[date]:
    start = date_from_stored(plan.get("start_date"))
    if start is None:
        return []
    start = monday_of(start)
    return [start + timedelta(days=offset) for offset in range(7)]


def add_plan_meal(plan: dict, day: date, meal: dict) -> list:
    days = []
    placed = False
    for entry in plan.get("days") or []:
        current = dict(entry)
        current_date = date_from_stored(current.get("date"))
        if current_date == day:
            current["meals"] = list(current.get("meals") or []) + [meal]
            placed = True
        days.append(current)
    if not placed:
        days.append({"date": as_utc_midnight(day), "meals": [meal]})
    days.sort(key=lambda entry: date_from_stored(entry.get("date")) or day)
    return days


def remove_plan_meal(plan: dict, day: date, index: int, recipe_id) -> list | None:
    days = []
    removed = False
    for entry in plan.get("days") or []:
        current = dict(entry)
        if date_from_stored(current.get("date")) != day:
            days.append(current)
            continue
        meals = list(current.get("meals") or [])
        if index < 0 or index >= len(meals) or meals[index].get("recipe_id") != recipe_id:
            return None
        del meals[index]
        removed = True
        if meals:
            current["meals"] = meals
            days.append(current)
    if not removed:
        return None
    return days


def shift_plan_days(days: list, old_start: date, new_start: date) -> list:
    delta = monday_of(new_start) - monday_of(old_start)
    shifted = []
    for day in days or []:
        current = date_from_stored(day.get("date"))
        if current is None or delta == timedelta(0):
            shifted.append(day)
            continue
        shifted.append({**day, "date": as_utc_midnight(current + delta)})
    return shifted


def status_label(status: str) -> str:
    if status == ARCHIVED:
        return "Archived"
    return "Active"


def build_meal_plan_document(*, user_id, name: str, start: date, now=None) -> dict:
    """Build a meal_plans document. user_id is the session user's ObjectId."""
    stamp = now or utc_now()
    week_start = monday_of(start)
    return {
        "user_id": user_id,
        "name": name.strip(),
        "start_date": as_utc_midnight(week_start),
        "days": [],
        "status": ACTIVE,
        "created_at": stamp,
        "updated_at": stamp,
    }


def present_meal_plan(plan: dict) -> dict:
    start = date_from_stored(plan.get("start_date"))
    status = plan.get("status") or ACTIVE
    meal_count = planned_meal_count(plan)
    meal_label = "1 planned meal" if meal_count == 1 else f"{meal_count} planned meals"
    return {
        "id": str(plan["_id"]),
        "name": plan.get("name") or "Meal plan",
        "status": status,
        "status_label": status_label(status),
        "range_label": format_week_range(start) if start else "",
        "period_label": format_week_period(start, spaced=True) if start else "",
        "meal_count": meal_count,
        "meal_label": meal_label,
    }
