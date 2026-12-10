from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from pymongo.errors import DuplicateKeyError

from config.mongo import get_db
from core.filters_ui import build_status_options
from core.ids import generate_name_id
from core.notices import already_exists, created, reactivated, suspended, updated
from core.pagination import (
    DEFAULT_PER_PAGE,
    combine_mongo_clauses,
    escape_regex,
    list_url_with_page,
    page_number,
    paginate_collection,
    status_mongo_clause,
)
from core.store import (
    ensure_indexes,
    filters_are_active,
    find_by_name_id,
    list_filter_values,
    list_url_with_filters,
)
from users.decorators import admin_required
from users.permissions import apply_guest_list_scope, can_view_inactive_catalog
from users.session import get_current_user

from .images import (
    available_category_images,
    category_image_url,
    default_image_for_name_id,
    normalize_category_image,
)
from .kinds import CATEGORY_KINDS

CATEGORIES_PER_PAGE = DEFAULT_PER_PAGE


def _kind_config(kind):
    config = CATEGORY_KINDS.get(kind)
    if config is None:
        raise Http404("Unknown category kind.")
    return config


def _collection(db, kind):
    return db[_kind_config(kind)["collection"]]


def _get_category_or_404(db, kind, name_id):
    category = find_by_name_id(_collection(db, kind), name_id)
    if category is None:
        raise Http404("Category not found.")
    return category


def _form_from_post(post):
    return {
        "name": post.get("name", "").strip(),
        "description": post.get("description", "").strip(),
        "image": post.get("image", "").strip(),
        "active": post.get("active") == "on",
    }


def _supports_category_images(kind: str) -> bool:
    return kind in {"products", "recipes"}


def _image_form_context(kind: str, form: dict) -> dict:
    if not _supports_category_images(kind):
        return {"image_choices": [], "supports_images": False}
    name_id = generate_name_id(form.get("name", ""))
    choices = available_category_images(kind, name_id=name_id)
    selected = normalize_category_image(
        form.get("image", ""),
        name_id=name_id,
        kind=kind,
    )
    selected_preview = next(
        (choice["preview_url"] for choice in choices if choice["value"] == selected),
        choices[0]["preview_url"],
    )
    return {
        "supports_images": True,
        "image_choices": choices,
        "selected_image": selected,
        "selected_image_url": selected_preview,
    }


def _page_context(kind, **extra):
    return {"kind": kind, "kind_config": _kind_config(kind), **extra}


def category_hub(request):
    return render(request, "categories/hub.html")


def _list_redirect(kind, request):
    filters = list_filter_values(request)
    return redirect(
        list_url_with_page(
            reverse("category_list", kwargs={"kind": kind}),
            filters,
            page_number(request),
        )
    )


def _categories_mongo_query(filters: dict) -> dict:
    clauses: list[dict] = []
    status_clause = status_mongo_clause(filters.get("status") or "all")
    if status_clause:
        clauses.append(status_clause)

    query_text = (filters.get("q") or "").strip()
    if query_text:
        pattern = escape_regex(query_text)
        clauses.append(
            {
                "$or": [
                    {"name": {"$regex": pattern, "$options": "i"}},
                    {"description": {"$regex": pattern, "$options": "i"}},
                ]
            }
        )
    return combine_mongo_clauses(clauses)


def _item_counts_by_category(db, kind: str, category_ids: list, *, active_only: bool) -> dict:
    """Map category ObjectId -> number of linked products or recipes."""
    if not category_ids:
        return {}

    config = _kind_config(kind)
    collection = db[config["count_collection"]]
    field = config["count_field"]
    match: dict = {}
    if active_only:
        match["active"] = {"$ne": False}

    if field == "category_ids":
        match["category_ids"] = {"$in": category_ids}
        pipeline = [
            {"$match": match},
            {"$unwind": "$category_ids"},
            {"$match": {"category_ids": {"$in": category_ids}}},
            {"$group": {"_id": "$category_ids", "count": {"$sum": 1}}},
        ]
    else:
        match[field] = {"$in": category_ids}
        pipeline = [
            {"$match": match},
            {"$group": {"_id": f"${field}", "count": {"$sum": 1}}},
        ]

    return {
        row["_id"]: int(row["count"])
        for row in collection.aggregate(pipeline)
        if row.get("_id") is not None
    }


def _category_target_url(kind: str, name_id: str) -> str:
    config = _kind_config(kind)
    return list_url_with_filters(
        reverse(config["target_list"]),
        {"category": name_id},
    )


def _format_item_count(kind: str, count: int) -> str:
    config = _kind_config(kind)
    label = config["count_singular"] if count == 1 else config["count_plural"]
    return f"{count} {label}"


def category_list(request, kind):
    _kind_config(kind)
    db = get_db()
    ensure_indexes(db)
    current_user = get_current_user(request)
    filters = apply_guest_list_scope(
        current_user,
        list_filter_values(request),
    )
    show_status_filter = can_view_inactive_catalog(current_user)
    url_filters = dict(filters)
    if not show_status_filter:
        url_filters["status"] = "all"
    list_url = reverse("category_list", kwargs={"kind": kind})
    pagination = paginate_collection(
        _collection(db, kind),
        _categories_mongo_query(filters),
        sort=[("name", 1)],
        page=page_number(request),
        per_page=CATEGORIES_PER_PAGE,
        base_url=list_url,
        filters=url_filters,
    )
    page_items = list(pagination["items"])
    counts = _item_counts_by_category(
        db,
        kind,
        [item["_id"] for item in page_items],
        active_only=not show_status_filter,
    )
    items = [
        {
            **item,
            "active": item.get("active", True),
            "card_image_url": category_image_url(kind, item),
            "target_url": _category_target_url(kind, item.get("name_id", "")),
            "item_count": counts.get(item["_id"], 0),
            "item_count_label": _format_item_count(kind, counts.get(item["_id"], 0)),
        }
        for item in page_items
    ]
    return render(
        request,
        "categories/list.html",
        _page_context(
            kind,
            categories=items,
            filters=url_filters,
            filters_active=filters_are_active(url_filters),
            clear_url=list_url,
            search_placeholder="Search by name or description...",
            status_filter_options=(
                build_status_options(
                    list_url,
                    url_filters,
                    all_label="All categories",
                )
                if show_status_filter
                else []
            ),
            pagination=pagination,
        ),
    )


@admin_required
def category_create(request, kind):
    config = _kind_config(kind)
    errors = []
    form = {
        "name": "",
        "description": "",
        "image": default_image_for_name_id("", kind=kind)
        if _supports_category_images(kind)
        else "",
        "active": True,
    }

    if request.method == "POST":
        form = _form_from_post(request.POST)
        form["active"] = True
        name_id = generate_name_id(form["name"])
        if _supports_category_images(kind):
            form["image"] = normalize_category_image(
                form.get("image", ""),
                name_id=name_id,
                kind=kind,
            )

        if not form["name"]:
            errors.append("Name is required.")
        if not name_id:
            errors.append("Name could not be converted into a unique name_id.")

        db = get_db()
        ensure_indexes(db)
        collection = _collection(db, kind)
        if name_id and find_by_name_id(collection, name_id):
            already_exists(request, "category")
        elif not errors:
            document = {
                "name": form["name"],
                "name_id": name_id,
                "description": form["description"],
                "active": True,
            }
            if _supports_category_images(kind):
                document["image"] = form["image"]
            try:
                collection.insert_one(document)
            except DuplicateKeyError:
                already_exists(request, "category")
            else:
                created(request, "Category")
                return redirect("category_list", kind=kind)

    return render(
        request,
        "categories/form.html",
        _page_context(
            kind,
            form=form,
            errors=errors,
            is_edit=False,
            heading=config["add_heading"],
            submit_label=config["create_label"],
            **_image_form_context(kind, form),
        ),
    )


@admin_required
def category_edit(request, kind, name_id):
    config = _kind_config(kind)
    db = get_db()
    ensure_indexes(db)
    collection = _collection(db, kind)
    category = _get_category_or_404(db, kind, name_id)
    errors = []
    form = {
        "name": category.get("name", ""),
        "description": category.get("description", ""),
        "image": normalize_category_image(
            category.get("image", ""),
            name_id=category.get("name_id", ""),
            kind=kind,
        )
        if _supports_category_images(kind)
        else "",
        "active": category.get("active", True),
    }

    if request.method == "POST":
        form = _form_from_post(request.POST)
        next_name_id = generate_name_id(form["name"])
        if _supports_category_images(kind):
            form["image"] = normalize_category_image(
                form.get("image", ""),
                name_id=next_name_id,
                kind=kind,
            )

        if not form["name"]:
            errors.append("Name is required.")
        if not next_name_id:
            errors.append("Name could not be converted into a unique name_id.")
        elif find_by_name_id(collection, next_name_id, exclude_id=category["_id"]):
            already_exists(request, "category")
        elif not errors:
            updates = {
                "name": form["name"],
                "name_id": next_name_id,
                "description": form["description"],
                "active": form["active"],
            }
            if _supports_category_images(kind):
                updates["image"] = form["image"]
            try:
                collection.update_one(
                    {"_id": category["_id"]},
                    {"$set": updates},
                )
            except DuplicateKeyError:
                already_exists(request, "category")
            else:
                updated(request, "Category")
                return redirect("category_list", kind=kind)

    return render(
        request,
        "categories/form.html",
        _page_context(
            kind,
            form=form,
            errors=errors,
            is_edit=True,
            heading=f"Edit {category['name']}",
            submit_label=config["save_label"],
            name_id=category["name_id"],
            **_image_form_context(kind, form),
        ),
    )


@admin_required
@require_POST
def category_set_active(request, kind, name_id):
    _kind_config(kind)
    db = get_db()
    category = _get_category_or_404(db, kind, name_id)
    active = request.POST.get("active") == "1"
    _collection(db, kind).update_one(
        {"_id": category["_id"]},
        {"$set": {"active": active}},
    )
    if active:
        reactivated(request, "Category")
    else:
        suspended(request, "Category")
    return _list_redirect(kind, request)
