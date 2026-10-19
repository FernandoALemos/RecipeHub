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
)
from users.decorators import admin_required
from users.permissions import apply_guest_list_scope, can_view_inactive_catalog
from users.session import get_current_user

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
        "active": post.get("active") == "on",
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


def category_list(request, kind):
    _kind_config(kind)
    db = get_db()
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
    items = [
        {**item, "active": item.get("active", True)} for item in pagination["items"]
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
            search_placeholder="Search by name or description",
            status_filter_options=(
                build_status_options(list_url, url_filters)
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
    form = {"name": "", "description": "", "active": True}

    if request.method == "POST":
        form = _form_from_post(request.POST)
        form["active"] = True
        name_id = generate_name_id(form["name"])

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
            try:
                collection.insert_one(
                    {
                        "name": form["name"],
                        "name_id": name_id,
                        "description": form["description"],
                        "active": True,
                    }
                )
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
        "active": category.get("active", True),
    }

    if request.method == "POST":
        form = _form_from_post(request.POST)
        next_name_id = generate_name_id(form["name"])

        if not form["name"]:
            errors.append("Name is required.")
        if not next_name_id:
            errors.append("Name could not be converted into a unique name_id.")
        elif find_by_name_id(collection, next_name_id, exclude_id=category["_id"]):
            already_exists(request, "category")
        elif not errors:
            try:
                collection.update_one(
                    {"_id": category["_id"]},
                    {
                        "$set": {
                            "name": form["name"],
                            "name_id": next_name_id,
                            "description": form["description"],
                            "active": form["active"],
                        }
                    },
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
