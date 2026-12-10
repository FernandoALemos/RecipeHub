from bson import ObjectId
from bson.errors import InvalidId
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from config.mongo import get_db
from core.notices import created, updated
from core.store import ensure_indexes
from favorites.store import favorite_ids
from meal_plans.documents import date_from_stored, format_week_period, present_meal_plan
from products.images import product_image_url, product_placeholder_url, variant_image_url
from users.decorators import login_required
from users.session import get_current_user

from .catalog import product_catalog
from .demo import SAMPLE_CHECKLIST, SAMPLE_LIST_CARDS
from .documents import (
    SOURCE_MANUAL,
    SOURCE_MEAL_PLAN,
    SUGGESTED_LIST_NAME,
    build_shopping_list_document,
    format_list_date,
    present_list_item,
    present_shopping_list,
    progress_from_items,
    utc_now,
)
from .generate import build_items_from_meal_plan
from .item_forms import build_item_from_post, empty_item_form, find_item, form_from_item


def _list_date_label(document, plans_by_id) -> str:
    if document.get("meal_plan_id"):
        plan = plans_by_id.get(document.get("meal_plan_id"))
        start = date_from_stored((plan or {}).get("start_date"))
        if start is not None:
            return format_week_period(start, spaced=True)
    return format_list_date(document.get("created_at"))


def lists_for_user(db, user) -> list[dict]:
    documents = list(
        db.shopping_lists.find({"user_id": user["_id"]}).sort(
            [("updated_at", -1), ("created_at", -1)]
        )
    )
    plan_ids = [document.get("meal_plan_id") for document in documents if document.get("meal_plan_id")]
    plans_by_id = {}
    if plan_ids:
        plans_by_id = {
            plan["_id"]: plan
            for plan in db.meal_plans.find(
                {"_id": {"$in": plan_ids}, "user_id": user["_id"]},
                {"start_date": 1},
            )
        }
    presented = []
    for document in documents:
        item = present_shopping_list(document)
        item["date_label"] = _list_date_label(document, plans_by_id)
        presented.append(item)
    return presented


def _status_filter(raw) -> str:
    value = (raw or "all").strip().lower()
    if value in {"active", "completed"}:
        return value
    return "all"


def _list_stats(lists: list[dict]) -> dict:
    completed = sum(1 for item in lists if item.get("progress_kind") == "done")
    return {
        "total": len(lists),
        "active": len(lists) - completed,
        "completed": completed,
    }


def _filtered_lists(lists: list[dict], status_filter: str) -> list[dict]:
    if status_filter == "active":
        return [item for item in lists if item.get("progress_kind") != "done"]
    if status_filter == "completed":
        return [item for item in lists if item.get("progress_kind") == "done"]
    return lists


def grouped_list_items(db, items: list) -> list[dict]:
    product_ids = [item.get("product_id") for item in items if item.get("product_id")]
    variant_ids = [item.get("variant_id") for item in items if item.get("variant_id")]
    products = {
        product["_id"]: product
        for product in db.products.find({"_id": {"$in": product_ids}})
    } if product_ids else {}
    variants = {
        variant["_id"]: variant
        for variant in db.product_variants.find({"_id": {"$in": variant_ids}})
    } if variant_ids else {}
    category_ids = [
        product.get("category_id")
        for product in products.values()
        if product.get("category_id")
    ]
    categories = {
        category["_id"]: category
        for category in db.product_categories.find({"_id": {"$in": category_ids}})
    } if category_ids else {}

    groups: dict[str, list] = {}
    for item in items:
        shown = present_list_item(item)
        product = products.get(item.get("product_id"))
        variant = variants.get(item.get("variant_id")) if item.get("variant_id") else None
        if variant is not None:
            shown["image_url"] = variant_image_url(variant, product)
        else:
            shown["image_url"] = product_image_url(product)
        category = categories.get((product or {}).get("category_id"))
        group_name = (category or {}).get("name") or "Other"
        groups.setdefault(group_name, []).append(shown)

    names = sorted(groups, key=lambda name: (name == "Other", name.lower()))
    return [{"name": name, "items": groups[name]} for name in names]


def sample_checklist(db) -> dict:
    from .demo import SAMPLE_CHECKLIST

    catalog = list(db.products.find({}, {"name": 1, "image": 1}))

    def match_product(sample_name: str):
        needle = sample_name.strip().lower()
        exact = None
        partial = None
        partial_len = 0
        for product in catalog:
            name = (product.get("name") or "").strip().lower()
            if not name:
                continue
            if name == needle:
                exact = product
                break
            if name in needle and len(name) > partial_len:
                partial = product
                partial_len = len(name)
        return exact or partial

    groups: dict[str, list] = {}
    for item in SAMPLE_CHECKLIST["items"]:
        product = match_product(item["name"])
        category_name = item.get("category") or "Other"
        shown = {
            **item,
            "image_url": product_image_url(product) if product else product_placeholder_url(),
            "category": category_name,
        }
        groups.setdefault(category_name, []).append(shown)
    return {
        "name": SAMPLE_CHECKLIST["name"],
        "groups": [{"name": name, "items": rows} for name, rows in groups.items()],
        "items": [item for rows in groups.values() for item in rows],
    }


def load_lists(user) -> list[dict]:
    db = get_db()
    ensure_indexes(db)
    return lists_for_user(db, user)


def _owned_list(db, user, list_id: str):
    try:
        oid = ObjectId(list_id)
    except (InvalidId, TypeError):
        raise Http404("Shopping list not found.")
    document = db.shopping_lists.find_one({"_id": oid, "user_id": user["_id"]})
    if document is None:
        raise Http404("Shopping list not found.")
    return document


def _owned_plans(db, user) -> list[dict]:
    cursor = db.meal_plans.find({"user_id": user["_id"]}).sort(
        [("updated_at", -1), ("created_at", -1)]
    )
    return [present_meal_plan(plan) for plan in cursor]


def _owned_plan(db, user, plan_id: str):
    try:
        oid = ObjectId(plan_id)
    except (InvalidId, TypeError):
        return None
    return db.meal_plans.find_one({"_id": oid, "user_id": user["_id"]})


def _save_items(db, document, user, items):
    db.shopping_lists.update_one(
        {"_id": document["_id"], "user_id": user["_id"]},
        {"$set": {"items": items, "updated_at": utc_now()}},
    )


def _item_form_context(db, document, *, form, errors, heading, submit_label, item_id=""):
    include_ids = []
    include_variant_ids = []
    if form.get("product_id"):
        try:
            include_ids.append(ObjectId(form["product_id"]))
        except (InvalidId, TypeError):
            pass
    if form.get("variant_id"):
        try:
            include_variant_ids.append(ObjectId(form["variant_id"]))
        except (InvalidId, TypeError):
            pass
    options, catalog, _by_id, _variants = product_catalog(
        db,
        include_ids=include_ids,
        include_variant_ids=include_variant_ids,
    )
    saved_products = favorite_ids(db, {"_id": document["user_id"]}, "product")
    for option in options:
        option["is_favorite"] = option["id"] in saved_products
    return {
        "shopping_list": present_shopping_list(document),
        "form": form,
        "errors": errors,
        "heading": heading,
        "submit_label": submit_label,
        "item_id": item_id,
        "product_options": options,
        "product_catalog": catalog,
    }


@require_GET
def shopping_list_list(request):
    """Public sample for guests. Signed-in users see only their own lists."""
    user = get_current_user(request)
    lists = load_lists(user) if user is not None else []
    status_filter = _status_filter(request.GET.get("status"))
    show_sample = user is None or not lists
    demo_checklist = SAMPLE_CHECKLIST
    if show_sample:
        try:
            demo_checklist = sample_checklist(get_db())
        except Exception:
            demo_checklist = {
                **SAMPLE_CHECKLIST,
                "groups": [{"name": "Sample items", "items": SAMPLE_CHECKLIST["items"]}],
            }
    return render(
        request,
        "shopping_lists/list.html",
        {
            "lists": _filtered_lists(lists, status_filter),
            "has_any_lists": bool(lists),
            "list_stats": _list_stats(lists),
            "status_filter": status_filter,
            "demo_cards": SAMPLE_LIST_CARDS,
            "demo_checklist": demo_checklist,
            "show_login_prompt": user is None,
            "show_sample": show_sample,
        },
    )


@login_required
def shopping_list_create(request):
    db = get_db()
    ensure_indexes(db)
    user = get_current_user(request)
    plans = _owned_plans(db, user)
    errors = []
    form = {
        "name": SUGGESTED_LIST_NAME,
        "source": SOURCE_MANUAL,
        "meal_plan_id": "",
    }

    if request.method != "POST":
        plan_id = (request.GET.get("meal_plan_id") or "").strip()
        if plan_id:
            plan = _owned_plan(db, user, plan_id)
            if plan is not None:
                form["source"] = SOURCE_MEAL_PLAN
                form["meal_plan_id"] = str(plan["_id"])
                plan_name = (plan.get("name") or "").strip()
                if plan_name:
                    form["name"] = f"{plan_name} groceries"[:80]

    if request.method == "POST":
        form["name"] = request.POST.get("name", "").strip()
        form["source"] = (request.POST.get("source") or SOURCE_MANUAL).strip()
        form["meal_plan_id"] = (request.POST.get("meal_plan_id") or "").strip()

        if form["source"] not in (SOURCE_MANUAL, SOURCE_MEAL_PLAN):
            errors.append("Choose how to create the list.")
            form["source"] = SOURCE_MANUAL

        if not form["name"]:
            errors.append("Name is required.")
        elif len(form["name"]) > 80:
            errors.append("Name must be 80 characters or fewer.")

        items = []
        meal_plan_name = ""
        meal_plan_id = None
        if form["source"] == SOURCE_MEAL_PLAN and not errors:
            if not form["meal_plan_id"]:
                errors.append("Choose a meal plan.")
            else:
                plan = _owned_plan(db, user, form["meal_plan_id"])
                if plan is None:
                    errors.append("Meal plan not found.")
                else:
                    meal_plan_id = plan["_id"]
                    meal_plan_name = plan.get("name") or ""
                    items = build_items_from_meal_plan(db, plan)
                    if not items:
                        errors.append(
                            "That meal plan has no recipes with ingredients yet."
                        )

        if not errors:
            result = db.shopping_lists.insert_one(
                build_shopping_list_document(
                    user_id=user["_id"],
                    name=form["name"],
                    source=form["source"],
                    meal_plan_id=meal_plan_id,
                    meal_plan_name=meal_plan_name,
                    items=items,
                )
            )
            created(request, "Shopping list")
            return redirect("shopping_list_detail", list_id=str(result.inserted_id))

    return render(
        request,
        "shopping_lists/form.html",
        {
            "form": form,
            "errors": errors,
            "plans": plans,
            "heading": "Create Shopping List",
            "submit_label": "Create Shopping List",
            "source_manual": SOURCE_MANUAL,
            "source_meal_plan": SOURCE_MEAL_PLAN,
        },
    )


@login_required
@require_GET
def shopping_list_detail(request, list_id):
    db = get_db()
    ensure_indexes(db)
    user = get_current_user(request)
    document = _owned_list(db, user, list_id)
    progress = progress_from_items(document.get("items") or [])
    presented = present_shopping_list(document)
    plans_by_id = {}
    if document.get("meal_plan_id"):
        plan = db.meal_plans.find_one(
            {"_id": document["meal_plan_id"], "user_id": user["_id"]},
            {"start_date": 1},
        )
        if plan is not None:
            plans_by_id[plan["_id"]] = plan
    presented["date_label"] = _list_date_label(document, plans_by_id)
    items = document.get("items") or []
    return render(
        request,
        "shopping_lists/detail.html",
        {
            "shopping_list": presented,
            "items": [present_list_item(item) for item in items],
            "item_groups": grouped_list_items(db, items),
            "progress": progress,
        },
    )


@login_required
@require_POST
def shopping_list_toggle_item(request, list_id):
    db = get_db()
    ensure_indexes(db)
    user = get_current_user(request)
    document = _owned_list(db, user, list_id)
    items = list(document.get("items") or [])
    item, index = find_item(items, request.POST.get("item_id"))
    if item is None:
        raise Http404("Item not found.")

    items[index] = {**item, "purchased": not bool(item.get("purchased"))}
    _save_items(db, document, user, items)
    return redirect("shopping_list_detail", list_id=str(document["_id"]))


@login_required
@require_http_methods(["GET", "POST"])
def shopping_list_add_item(request, list_id):
    db = get_db()
    ensure_indexes(db)
    user = get_current_user(request)
    document = _owned_list(db, user, list_id)
    errors = []
    form = empty_item_form()

    if request.method == "POST":
        _options, _catalog, products_by_id, variants_by_id = product_catalog(db)
        form, item, errors = build_item_from_post(
            request.POST,
            products_by_id,
            variants_by_id,
        )
        if not errors:
            items = list(document.get("items") or [])
            items.append(item)
            _save_items(db, document, user, items)
            updated(request, "Shopping list")
            return redirect("shopping_list_detail", list_id=str(document["_id"]))

    return render(
        request,
        "shopping_lists/item_form.html",
        _item_form_context(
            db,
            document,
            form=form,
            errors=errors,
            heading="Add item",
            submit_label="Save item",
        ),
    )


@login_required
@require_http_methods(["GET", "POST"])
def shopping_list_edit_item(request, list_id, item_id):
    db = get_db()
    ensure_indexes(db)
    user = get_current_user(request)
    document = _owned_list(db, user, list_id)
    items = list(document.get("items") or [])
    existing, index = find_item(items, item_id)
    if existing is None:
        raise Http404("Item not found.")

    errors = []
    form = form_from_item(existing)

    if request.method == "POST":
        include_ids = [existing.get("product_id")] if existing.get("product_id") else []
        include_variant_ids = (
            [existing.get("variant_id")] if existing.get("variant_id") else []
        )
        _options, _catalog, products_by_id, variants_by_id = product_catalog(
            db,
            include_ids=include_ids,
            include_variant_ids=include_variant_ids,
        )
        form, item, errors = build_item_from_post(
            request.POST,
            products_by_id,
            variants_by_id,
            existing=existing,
        )
        if not errors:
            items[index] = item
            _save_items(db, document, user, items)
            updated(request, "Shopping list")
            return redirect("shopping_list_detail", list_id=str(document["_id"]))

    return render(
        request,
        "shopping_lists/item_form.html",
        _item_form_context(
            db,
            document,
            form=form,
            errors=errors,
            heading="Edit item",
            submit_label="Save changes",
            item_id=str(existing.get("item_id") or ""),
        ),
    )


@login_required
@require_POST
def shopping_list_remove_item(request, list_id):
    db = get_db()
    ensure_indexes(db)
    user = get_current_user(request)
    document = _owned_list(db, user, list_id)
    items = list(document.get("items") or [])
    item, index = find_item(items, request.POST.get("item_id"))
    if item is None:
        raise Http404("Item not found.")
    del items[index]
    _save_items(db, document, user, items)
    updated(request, "Shopping list")
    return redirect("shopping_list_detail", list_id=str(document["_id"]))


@login_required
@require_POST
def shopping_list_refresh(request, list_id):
    """Rebuild items from the linked meal plan (all days)."""
    db = get_db()
    ensure_indexes(db)
    user = get_current_user(request)
    document = _owned_list(db, user, list_id)
    if document.get("source") != SOURCE_MEAL_PLAN or not document.get("meal_plan_id"):
        messages.error(request, "Only lists generated from a meal plan can be refreshed.")
        return redirect("shopping_list_detail", list_id=str(document["_id"]))

    plan = db.meal_plans.find_one(
        {"_id": document["meal_plan_id"], "user_id": user["_id"]}
    )
    if plan is None:
        messages.error(request, "The linked meal plan was not found.")
        return redirect("shopping_list_detail", list_id=str(document["_id"]))

    items = build_items_from_meal_plan(db, plan)
    db.shopping_lists.update_one(
        {"_id": document["_id"], "user_id": user["_id"]},
        {
            "$set": {
                "items": items,
                "meal_plan_name": plan.get("name") or "",
                "updated_at": utc_now(),
            }
        },
    )
    updated(request, "Shopping list")
    return redirect("shopping_list_detail", list_id=str(document["_id"]))
