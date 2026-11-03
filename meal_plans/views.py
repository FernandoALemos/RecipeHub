from datetime import date, datetime

from bson import ObjectId
from bson.errors import InvalidId
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST
from pymongo.errors import DuplicateKeyError

from core.notices import archived, created, meal_added, meal_removed, reactivated, updated
from core.store import ensure_indexes
from config.mongo import get_db
from users.decorators import login_required
from users.session import get_current_user

from .demo import SAMPLE_WEEK
from .documents import (
    ACTIVE,
    ARCHIVED,
    MEAL_LABELS,
    MEAL_TYPES,
    SUGGESTED_PLAN_NAME,
    add_plan_meal,
    as_utc_midnight,
    build_meal_plan_document,
    date_from_stored,
    format_week_period,
    monday_of,
    present_meal_plan,
    remove_plan_meal,
    shift_plan_days,
    utc_now,
    week_board,
    week_dates,
)

DUPLICATE_WEEK = "You already have an active plan for this week."


def plans_for_user(db, user) -> list[dict]:
    cursor = db.meal_plans.find({"user_id": user["_id"]}).sort(
        [("start_date", -1), ("created_at", -1)]
    )
    return [present_meal_plan(plan) for plan in cursor]


def load_plans(user) -> list[dict]:
    db = get_db()
    ensure_indexes(db)
    return plans_for_user(db, user)


@require_GET
def meal_plan_list(request):
    """Public sample for guests. Signed-in users see only their own plans."""
    user = get_current_user(request)
    plans = load_plans(user) if user is not None else []
    return render(
        request,
        "meal_plans/list.html",
        {
            "demo_days": SAMPLE_WEEK,
            "plans": plans,
            "show_login_prompt": user is None,
            "show_sample": user is None or not plans,
        },
    )


def _parse_start_date(raw: str) -> date | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _default_start() -> str:
    return monday_of(date.today()).isoformat()


def _apply_week(form) -> str:
    """Snap the posted day to Monday and describe that week."""
    start = _parse_start_date(form.get("start_date"))
    if start is None:
        return ""
    week_start = monday_of(start)
    form["start_date"] = week_start.isoformat()
    return format_week_period(week_start)


def _active_week_taken(db, user_id, start_date: str, exclude_id=None) -> bool:
    week_start = _parse_start_date(start_date)
    if week_start is None:
        return False
    query = {
        "user_id": user_id,
        "start_date": as_utc_midnight(week_start),
        "status": ACTIVE,
    }
    if exclude_id is not None:
        query["_id"] = {"$ne": exclude_id}
    return db.meal_plans.find_one(query, {"_id": 1}) is not None


def _owned_plan(db, user, plan_id):
    try:
        oid = ObjectId(plan_id)
    except (InvalidId, TypeError):
        raise Http404("Meal plan not found.")
    plan = db.meal_plans.find_one({"_id": oid, "user_id": user["_id"]})
    if plan is None:
        raise Http404("Meal plan not found.")
    return plan


@login_required
def meal_plan_create(request):
    """Create a week plan for the session user. Guests never reach this view."""
    user = get_current_user(request)
    db = get_db()
    ensure_indexes(db)
    errors = []
    form = {"name": SUGGESTED_PLAN_NAME, "start_date": _default_start()}

    if request.method == "POST":
        form["name"] = (request.POST.get("name") or "").strip()
        form["start_date"] = (request.POST.get("start_date") or "").strip()
        week_summary = _apply_week(form)
        if not form["name"]:
            errors.append("Name is required.")
        elif len(form["name"]) > 80:
            errors.append("Name must be 80 characters or fewer.")
        if not week_summary:
            errors.append("Week start date is required.")
        elif _active_week_taken(db, user["_id"], form["start_date"]):
            errors.append(DUPLICATE_WEEK)
        if not errors:
            try:
                db.meal_plans.insert_one(
                    build_meal_plan_document(
                        user_id=user["_id"],
                        name=form["name"],
                        start=_parse_start_date(form["start_date"]),
                    )
                )
            except DuplicateKeyError:
                errors.append(DUPLICATE_WEEK)
            else:
                created(request, "Meal plan")
                return redirect("meal_plan_list")
    else:
        week_summary = _apply_week(form)

    return render(
        request,
        "meal_plans/form.html",
        {
            "heading": "Create Meal Plan",
            "submit_label": "Create Meal Plan",
            "form": form,
            "errors": errors,
            "week_summary": week_summary,
        },
    )


def _recipe_names(db, plan) -> dict:
    recipe_ids = []
    for day in plan.get("days") or []:
        for meal in day.get("meals") or []:
            recipe_id = meal.get("recipe_id")
            if recipe_id is not None:
                recipe_ids.append(recipe_id)
    if not recipe_ids:
        return {}
    return {
        recipe["_id"]: recipe.get("name") or "Recipe"
        for recipe in db.recipes.find({"_id": {"$in": recipe_ids}}, {"name": 1})
    }


def _recipe_choices(db) -> list[dict]:
    choices = []
    for recipe in db.recipes.find({"active": {"$ne": False}}, {"name": 1, "servings": 1}).sort("name", 1):
        servings = recipe.get("servings") or 1
        choices.append(
            {
                "id": str(recipe["_id"]),
                "name": recipe.get("name") or "Recipe",
                "servings": servings,
            }
        )
    return choices


def _recipe_ids_from_post(request):
    recipe_ids = []
    for raw in request.POST.getlist("recipe_id"):
        text = (raw or "").strip()
        if not text:
            continue
        try:
            recipe_id = ObjectId(text)
        except (InvalidId, TypeError):
            return [], True
        if recipe_id not in recipe_ids:
            recipe_ids.append(recipe_id)
    return recipe_ids, False


def _parse_servings(raw: str):
    text = (raw or "").strip()
    if not text.isdigit():
        return None
    value = int(text)
    if value < 1:
        return None
    return value


@login_required
@require_GET
def meal_plan_detail(request, plan_id):
    user = get_current_user(request)
    db = get_db()
    ensure_indexes(db)
    plan = _owned_plan(db, user, plan_id)
    presented = present_meal_plan(plan)
    return render(
        request,
        "meal_plans/detail.html",
        {
            "plan": presented,
            "days": week_board(plan, _recipe_names(db, plan)),
            "recipes": _recipe_choices(db),
            "meal_types": [(code, MEAL_LABELS[code]) for code in MEAL_TYPES],
            "can_edit_meals": presented["status"] == ACTIVE,
        },
    )


@login_required
@require_POST
def meal_plan_add_meal(request, plan_id):
    user = get_current_user(request)
    db = get_db()
    ensure_indexes(db)
    plan = _owned_plan(db, user, plan_id)
    if plan.get("status") != ACTIVE:
        messages.error(request, "Archived meal plans can't be changed.")
        return redirect("meal_plan_detail", plan_id=str(plan["_id"]))

    day = _parse_start_date(request.POST.get("date"))
    meal_type = (request.POST.get("meal_type") or "").strip()
    servings = _parse_servings(request.POST.get("servings"))
    recipe_ids, invalid_recipe = _recipe_ids_from_post(request)

    if day not in week_dates(plan):
        messages.error(request, "Choose a day in this week.")
    elif meal_type not in MEAL_TYPES:
        messages.error(request, "Choose a meal.")
    elif invalid_recipe or not recipe_ids:
        messages.error(request, "Choose a recipe.")
    elif servings is None:
        messages.error(request, "Servings must be at least 1.")
    else:
        available = {
            recipe["_id"]
            for recipe in db.recipes.find(
                {"_id": {"$in": recipe_ids}, "active": {"$ne": False}},
                {"_id": 1},
            )
        }
        if len(available) != len(recipe_ids):
            messages.error(request, "That recipe is not available.")
        else:
            current = plan
            for recipe_id in recipe_ids:
                days = add_plan_meal(
                    current,
                    day,
                    {"meal_type": meal_type, "recipe_id": recipe_id, "servings": servings},
                )
                current = {**plan, "days": days}
            db.meal_plans.update_one(
                {"_id": plan["_id"], "user_id": user["_id"]},
                {"$set": {"days": current["days"], "updated_at": utc_now()}},
            )
            meal_added(request, len(recipe_ids))
    return redirect("meal_plan_detail", plan_id=str(plan["_id"]))


@login_required
@require_POST
def meal_plan_remove_meal(request, plan_id):
    user = get_current_user(request)
    db = get_db()
    ensure_indexes(db)
    plan = _owned_plan(db, user, plan_id)
    if plan.get("status") != ACTIVE:
        messages.error(request, "Archived meal plans can't be changed.")
        return redirect("meal_plan_detail", plan_id=str(plan["_id"]))

    day = _parse_start_date(request.POST.get("date"))
    try:
        index = int(request.POST.get("index"))
    except (TypeError, ValueError):
        index = -1
    try:
        recipe_id = ObjectId((request.POST.get("recipe_id") or "").strip())
    except (InvalidId, TypeError):
        recipe_id = None

    updated_days = None
    if day is not None and recipe_id is not None:
        updated_days = remove_plan_meal(plan, day, index, recipe_id)
    if updated_days is None:
        messages.error(request, "That meal is no longer on this day.")
    else:
        db.meal_plans.update_one(
            {"_id": plan["_id"], "user_id": user["_id"]},
            {"$set": {"days": updated_days, "updated_at": utc_now()}},
        )
        meal_removed(request)
    return redirect("meal_plan_detail", plan_id=str(plan["_id"]))


@login_required
def meal_plan_edit(request, plan_id):
    user = get_current_user(request)
    db = get_db()
    ensure_indexes(db)
    plan = _owned_plan(db, user, plan_id)
    errors = []
    start = date_from_stored(plan.get("start_date"))
    form = {
        "name": plan.get("name") or "",
        "start_date": start.isoformat() if start else _default_start(),
    }

    if request.method == "POST":
        form["name"] = (request.POST.get("name") or "").strip()
        form["start_date"] = (request.POST.get("start_date") or "").strip()
        week_summary = _apply_week(form)
        if not form["name"]:
            errors.append("Name is required.")
        elif len(form["name"]) > 80:
            errors.append("Name must be 80 characters or fewer.")
        if not week_summary:
            errors.append("Week start date is required.")
        elif plan.get("status") == ACTIVE and _active_week_taken(
            db, user["_id"], form["start_date"], exclude_id=plan["_id"]
        ):
            errors.append(DUPLICATE_WEEK)
        if not errors:
            week_start = _parse_start_date(form["start_date"])
            updates = {
                "name": form["name"],
                "start_date": as_utc_midnight(week_start),
                "updated_at": utc_now(),
            }
            if start is not None:
                updates["days"] = shift_plan_days(plan.get("days") or [], start, week_start)
            try:
                db.meal_plans.update_one(
                    {"_id": plan["_id"], "user_id": user["_id"]},
                    {"$set": updates},
                )
            except DuplicateKeyError:
                errors.append(DUPLICATE_WEEK)
            else:
                updated(request, "Meal plan")
                return redirect("meal_plan_detail", plan_id=str(plan["_id"]))
    else:
        week_summary = _apply_week(form)

    return render(
        request,
        "meal_plans/form.html",
        {
            "heading": "Edit Meal Plan",
            "submit_label": "Save",
            "form": form,
            "errors": errors,
            "week_summary": week_summary,
        },
    )


@login_required
@require_POST
def meal_plan_archive(request, plan_id):
    user = get_current_user(request)
    db = get_db()
    ensure_indexes(db)
    plan = _owned_plan(db, user, plan_id)
    if plan.get("status") != ARCHIVED:
        db.meal_plans.update_one(
            {"_id": plan["_id"], "user_id": user["_id"]},
            {"$set": {"status": ARCHIVED, "updated_at": utc_now()}},
        )
        archived(request, "Meal plan")
    return redirect("meal_plan_list")


@login_required
@require_POST
def meal_plan_reactivate(request, plan_id):
    user = get_current_user(request)
    db = get_db()
    ensure_indexes(db)
    plan = _owned_plan(db, user, plan_id)
    start = date_from_stored(plan.get("start_date"))
    start_text = start.isoformat() if start else ""
    if _active_week_taken(db, user["_id"], start_text, exclude_id=plan["_id"]):
        messages.error(request, DUPLICATE_WEEK)
        return redirect("meal_plan_list")
    try:
        db.meal_plans.update_one(
            {"_id": plan["_id"], "user_id": user["_id"]},
            {"$set": {"status": ACTIVE, "updated_at": utc_now()}},
        )
    except DuplicateKeyError:
        messages.error(request, DUPLICATE_WEEK)
    else:
        reactivated(request, "Meal plan")
    return redirect("meal_plan_list")
