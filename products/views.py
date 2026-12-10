from bson import ObjectId
from bson.errors import InvalidId
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from pymongo.errors import DuplicateKeyError

from config.mongo import get_db
from favorites.store import favorite_ids, is_favorite
from core.catalog import MEASUREMENT_TYPES, UNITS
from core.ids import generate_name_id
from core.notices import already_exists, created, reactivated, suspended, updated
from core.filters_ui import (
    build_active_chips,
    build_choice_options,
    build_filter_modal_nav,
    build_status_options,
    group_options_alphabetically,
)
from core.pagination import (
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
    known_measurement_types,
    known_units,
    list_filter_values,
)
from users.decorators import admin_required, login_required
from users.permissions import (
    apply_guest_list_scope,
    can_view_inactive_catalog,
    resolve_active_on_create,
    resolve_active_on_edit,
)
from users.session import get_current_user

from .images import (
    empty_image,
    image_form_state,
    process_image_post,
    product_image_url,
    product_placeholder_url,
    product_upload_path,
    variant_image_url,
    variant_upload_path,
)
from core.entity_images import normalize_image_doc

PRODUCTS_PER_PAGE = 24
SIDEBAR_VISIBLE = 8
_MEASUREMENT_LABELS = dict(MEASUREMENT_TYPES)


def _parse_aliases(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def _get_product_or_404(db, name_id):
    product = find_by_name_id(db.products, name_id)
    if product is None:
        raise Http404("Product not found.")
    return product


def _category_options(db, include_id=None):
    options = []
    for item in db.product_categories.find().sort("name", 1):
        is_current = include_id is not None and item["_id"] == include_id
        if item.get("active", True) or is_current:
            label = item["name"]
            if not item.get("active", True):
                label = f"{label} (suspended)"
            options.append({"id": str(item["_id"]), "name": label})
    return options


def _empty_product_form():
    return {
        "name": "",
        "description": "",
        "category_id": "",
        "aliases": "",
        "measurement_types": [],
        "allowed_units": [],
        "default_unit": "",
        "image": empty_image(),
        "active": True,
    }


def _form_from_product(product):
    return {
        "name": product.get("name", ""),
        "description": product.get("description", ""),
        "category_id": str(product.get("category_id", "")),
        "aliases": ", ".join(product.get("aliases", [])),
        "measurement_types": product.get("measurement_types", []),
        "allowed_units": product.get("allowed_units", []),
        "default_unit": product.get("default_unit", ""),
        "image": normalize_image_doc(product.get("image")),
        "active": product.get("active", True),
    }


def _form_from_post(post):
    return {
        "name": post.get("name", "").strip(),
        "description": post.get("description", "").strip(),
        "category_id": post.get("category_id", "").strip(),
        "aliases": post.get("aliases", "").strip(),
        "measurement_types": known_measurement_types(post.getlist("measurement_types")),
        "allowed_units": known_units(post.getlist("allowed_units")),
        "default_unit": post.get("default_unit", "").strip(),
        "image": empty_image(),
        "active": post.get("active") == "on",
    }


def _validate_product_form(form, db, exclude_id=None):
    errors = []
    name_taken = False
    name_id = generate_name_id(form["name"])

    if not form["name"]:
        errors.append("Name is required.")
    if not name_id:
        errors.append("Name could not be converted into a unique name_id.")
    if not form["category_id"]:
        errors.append("Category is required.")
    if not form["measurement_types"]:
        errors.append("Select at least one measurement type.")
    if not form["allowed_units"]:
        errors.append("Select at least one allowed unit.")
    if not form["default_unit"]:
        errors.append("Default unit is required.")
    elif form["default_unit"] not in form["allowed_units"]:
        errors.append("Default unit must be one of the allowed units.")

    category = None
    if form["category_id"]:
        try:
            category = db.product_categories.find_one({"_id": ObjectId(form["category_id"])})
        except InvalidId:
            category = None
        if category is None:
            errors.append("Selected category was not found.")

    if name_id and find_by_name_id(db.products, name_id, exclude_id=exclude_id):
        name_taken = True

    return errors, name_id, category, name_taken


def _product_form_page(
    form,
    errors,
    categories,
    is_edit=False,
    heading="",
    submit_label="",
    name_id="",
):
    return {
        "form": form,
        "errors": errors,
        "categories": categories,
        "measurement_types": MEASUREMENT_TYPES,
        "units": UNITS,
        "is_edit": is_edit,
        "heading": heading,
        "submit_label": submit_label,
        "name_id": name_id,
    }


def _list_redirect(request):
    filters = list_filter_values(request, "category", "unit")
    return redirect(
        list_url_with_page(
            reverse("product_list"),
            filters,
            page_number(request),
        )
    )


def _products_mongo_query(db, filters: dict) -> dict:
    """Push list filters into a MongoDB query so skip/limit stay correct."""
    clauses: list[dict] = []

    status_clause = status_mongo_clause(filters.get("status") or "all")
    if status_clause:
        clauses.append(status_clause)

    query_text = (filters.get("q") or "").strip()
    if query_text:
        pattern = escape_regex(query_text)
        variant_product_ids = [
            item["product_id"]
            for item in db.product_variants.find(
                {"name": {"$regex": pattern, "$options": "i"}},
                {"product_id": 1},
            )
        ]
        name_match = [
            {"name": {"$regex": pattern, "$options": "i"}},
            {"aliases": {"$regex": pattern, "$options": "i"}},
        ]
        if variant_product_ids:
            name_match.append({"_id": {"$in": variant_product_ids}})
        clauses.append({"$or": name_match})

    category_name_id = (filters.get("category") or "").strip()
    if category_name_id:
        category = db.product_categories.find_one({"name_id": category_name_id})
        if category is None:
            # No matching category → empty result set.
            clauses.append({"_id": {"$exists": False}})
        else:
            clauses.append({"category_id": category["_id"]})

    unit = (filters.get("unit") or "").strip()
    if unit:
        clauses.append(
            {
                "$or": [
                    {"default_unit": unit},
                    {"allowed_units": unit},
                ]
            }
        )

    return combine_mongo_clauses(clauses)


def product_list(request):
    db = get_db()
    current_user = get_current_user(request)
    filters = apply_guest_list_scope(
        current_user,
        list_filter_values(request, "category", "unit"),
    )
    list_url = reverse("product_list")
    show_status_filter = can_view_inactive_catalog(current_user)
    # Guests are scoped to active in Mongo; keep status out of visible URLs/UI.
    url_filters = dict(filters)
    if not show_status_filter:
        url_filters["status"] = "all"
    categories = {item["_id"]: item for item in db.product_categories.find()}
    category_options = [
        {"id": item["name_id"], "name": item["name"]}
        for item in db.product_categories.find().sort("name", 1)
    ]
    unit_options = [{"id": code, "name": code} for code, _label in UNITS]
    mongo_query = _products_mongo_query(db, filters)
    pagination = paginate_collection(
        db.products,
        mongo_query,
        sort=[("name", 1)],
        page=page_number(request),
        per_page=PRODUCTS_PER_PAGE,
        base_url=list_url,
        filters=url_filters,
    )
    product_ids = [product["_id"] for product in pagination["items"]]
    variant_counts = {product_id: 0 for product_id in product_ids}
    if product_ids:
        count_query = {"product_id": {"$in": product_ids}}
        if not show_status_filter:
            count_query["active"] = {"$ne": False}
        for row in db.product_variants.aggregate(
            [
                {"$match": count_query},
                {"$group": {"_id": "$product_id", "count": {"$sum": 1}}},
            ]
        ):
            variant_counts[row["_id"]] = row["count"]
    saved_products = favorite_ids(db, get_current_user(request), "product")
    items = []
    for product in pagination["items"]:
        category = categories.get(product.get("category_id"))
        items.append(
            {
                **product,
                "category_name": category["name"] if category else "—",
                "active": product.get("active", True),
                "variant_count": variant_counts.get(product["_id"], 0),
                "variant_label": (
                    f"{variant_counts.get(product['_id'], 0)} variant"
                    f"{'' if variant_counts.get(product['_id'], 0) == 1 else 's'}"
                ),
                "image_url": product_image_url(product, category),
                "id": str(product["_id"]),
                "is_favorite": str(product["_id"]) in saved_products,
            }
        )
    category_labels = {item["id"]: item["name"] for item in category_options}
    unit_labels = {item["id"]: item["name"] for item in unit_options}
    category_filter_options = build_choice_options(
        list_url, url_filters, "category", category_options
    )
    unit_filter_options = build_choice_options(
        list_url, url_filters, "unit", unit_options
    )
    filter_nav = build_filter_modal_nav(
        list_url,
        url_filters,
        scalar_keys=["q", "category", "unit", "status"],
    )
    return render(
        request,
        "products/list.html",
        {
            "products": items,
            "filters": url_filters,
            "filters_active": filters_are_active(url_filters),
            "clear_url": list_url,
            "search_placeholder": "Search products or variants…",
            "category_filter_options": category_filter_options,
            "category_modal_groups": group_options_alphabetically(
                category_filter_options
            ),
            "unit_filter_options": unit_filter_options,
            "unit_modal_groups": group_options_alphabetically(unit_filter_options),
            "filter_nav": filter_nav,
            "status_filter_options": (
                build_status_options(list_url, url_filters) if show_status_filter else []
            ),
            "active_filter_chips": build_active_chips(
                list_url,
                url_filters,
                category_labels=category_labels,
                unit_labels=unit_labels,
                show_status=show_status_filter,
            ),
            "sidebar_visible": SIDEBAR_VISIBLE,
            "pagination": pagination,
        },
    )

@login_required
def product_create(request):
    db = get_db()
    ensure_indexes(db)
    categories = _category_options(db)
    errors = []
    form = _empty_product_form()

    if request.method == "POST":
        form = _form_from_post(request.POST)
        form["active"] = resolve_active_on_create()
        errors, name_id, category, name_taken = _validate_product_form(form, db)
        if name_taken:
            already_exists(request, "product")

        if not errors and not name_taken and category is not None:
            document = {
                "name": form["name"],
                "name_id": name_id,
                "description": form["description"],
                "aliases": _parse_aliases(form["aliases"]),
                "category_id": category["_id"],
                "measurement_types": form["measurement_types"],
                "allowed_units": form["allowed_units"],
                "default_unit": form["default_unit"],
                "image": empty_image(),
                "active": resolve_active_on_create(),
            }
            try:
                db.products.insert_one(document)
            except DuplicateKeyError:
                already_exists(request, "product")
            else:
                created(request, "Product")
                return redirect("product_list")

    return render(
        request,
        "products/form.html",
        _product_form_page(
            form,
            errors,
            categories,
            heading="Add product",
            submit_label="Create product",
        ),
    )


@login_required
def product_edit(request, name_id):
    db = get_db()
    ensure_indexes(db)
    product = _get_product_or_404(db, name_id)
    categories = _category_options(db, include_id=product.get("category_id"))
    errors = []
    form = _form_from_product(product)
    current_user = get_current_user(request)

    if request.method == "POST":
        form = _form_from_post(request.POST)
        form["active"] = resolve_active_on_edit(
            current_user,
            form["active"],
            product.get("active", True),
        )
        errors, next_name_id, category, name_taken = _validate_product_form(
            form,
            db,
            exclude_id=product["_id"],
        )
        if name_taken:
            already_exists(request, "product")

        if not errors and not name_taken and category is not None:
            updates = {
                "name": form["name"],
                "name_id": next_name_id,
                "description": form["description"],
                "aliases": _parse_aliases(form["aliases"]),
                "category_id": category["_id"],
                "measurement_types": form["measurement_types"],
                "allowed_units": form["allowed_units"],
                "default_unit": form["default_unit"],
                "active": form["active"],
            }
            try:
                db.products.update_one(
                    {"_id": product["_id"]},
                    {"$set": updates},
                )
            except DuplicateKeyError:
                already_exists(request, "product")
            else:
                updated(request, "Product")
                return redirect("product_list")

    return render(
        request,
        "products/form.html",
        _product_form_page(
            form,
            errors,
            categories,
            is_edit=True,
            heading=f"Edit {product['name']}",
            submit_label="Save product",
            name_id=product["name_id"],
        ),
    )


@admin_required
@require_POST
def product_image_update(request, name_id):
    """Update only the product image (upload, URL, or remove)."""
    db = get_db()
    ensure_indexes(db)
    product = _get_product_or_404(db, name_id)
    next_image, image_errors = process_image_post(
        request.POST,
        request.FILES,
        current=product.get("image"),
        target_relative_path=product_upload_path(product.get("name_id", name_id)),
    )
    if image_errors:
        for error in image_errors:
            messages.error(request, error)
        return redirect("product_detail", name_id=product["name_id"])

    db.products.update_one(
        {"_id": product["_id"]},
        {"$set": {"image": next_image or empty_image()}},
    )
    updated(request, "Product image")
    return redirect("product_detail", name_id=product["name_id"])


@admin_required
@require_POST
def product_variant_image_update(request, name_id, variant_name_id):
    """Update only a variant image (upload, URL, or remove)."""
    db = get_db()
    ensure_indexes(db)
    product = _get_product_or_404(db, name_id)
    variant = _variant_or_404(db, product, variant_name_id)
    next_image, image_errors = process_image_post(
        request.POST,
        request.FILES,
        current=variant.get("image"),
        target_relative_path=variant_upload_path(
            product.get("name_id", name_id),
            variant.get("name_id", variant_name_id),
        ),
    )
    if image_errors:
        for error in image_errors:
            messages.error(request, error)
        return redirect("product_detail", name_id=product["name_id"])

    db.product_variants.update_one(
        {"_id": variant["_id"]},
        {"$set": {"image": next_image or empty_image()}},
    )
    updated(request, "Variant image")
    return redirect("product_detail", name_id=product["name_id"])


CATEGORY_MARKS = {
    "dairy": "fa-bottle-water",
    "grains_cereals": "fa-wheat-awn",
    "flours_starches": "fa-wheat-awn",
    "eggs": "fa-egg",
    "fruits": "fa-lemon",
    "vegetables": "fa-carrot",
    "herbs_spices": "fa-leaf",
    "legumes": "fa-seedling",
    "oils_fats": "fa-droplet",
    "sweeteners": "fa-cube",
    "condiments_sauces": "fa-jar",
    "water_cooking_liquids": "fa-glass-water",
    "meat": "fa-drumstick-bite",
    "poultry": "fa-drumstick-bite",
    "fish_seafood": "fa-fish",
    "nuts_seeds": "fa-seedling",
    "other": "fa-box",
}


def _product_mark(category) -> str:
    if not category:
        return "fa-box"
    return CATEGORY_MARKS.get(category.get("name_id"), "fa-box")


def _visible_product(db, name_id, user):
    product = _get_product_or_404(db, name_id)
    if not product.get("active", True) and not can_view_inactive_catalog(user):
        raise Http404("Product not found.")
    return product


def _variant_or_404(db, product, variant_name_id):
    variant = db.product_variants.find_one(
        {"product_id": product["_id"], "name_id": variant_name_id}
    )
    if variant is None:
        raise Http404("Variant not found.")
    return variant


def _validate_variant_name(db, product, raw_name, exclude_id=None):
    name = (raw_name or "").strip()
    name_id = generate_name_id(name)
    errors = []
    taken = False
    if not name:
        errors.append("Name is required.")
    elif not name_id:
        errors.append("Name could not be converted into a unique name_id.")
    else:
        query = {"product_id": product["_id"], "name_id": name_id}
        if exclude_id is not None:
            query["_id"] = {"$ne": exclude_id}
        taken = db.product_variants.find_one(query) is not None
    return errors, name, name_id, taken


def _render_product_detail(
    request,
    db,
    product,
    add_name="",
    add_description="",
    add_errors=None,
):
    user = get_current_user(request)
    category = None
    if product.get("category_id"):
        category = db.product_categories.find_one({"_id": product["category_id"]})
    query = {"product_id": product["_id"]}
    if not can_view_inactive_catalog(user):
        query["active"] = {"$ne": False}
    product_fallback = product_image_url(product, category)
    variants = []
    for item in db.product_variants.find(query).sort("name", 1):
        image_state = image_form_state(
            item.get("image"),
            fallback_url=product_fallback,
        )
        variants.append(
            {
                "name": item.get("name", ""),
                "name_id": item.get("name_id", ""),
                "description": item.get("description", ""),
                "active": item.get("active", True),
                "image_url": variant_image_url(item, product, category),
                "has_own_image": image_state["has_own_image"],
                "image_url_value": image_state["image_url_value"],
                "preview_url": image_state["preview_url"],
                "fallback_url": image_state["fallback_url"],
            }
        )
    measurement_codes = product.get("measurement_types") or []
    allowed_units = product.get("allowed_units") or []
    return render(
        request,
        "products/detail.html",
        {
            "product": {
                "id": str(product["_id"]),
                "is_favorite": is_favorite(db, user, "product", product["_id"]),
                "name": product.get("name", ""),
                "name_id": product.get("name_id", ""),
                "description": product.get("description", ""),
                "active": product.get("active", True),
                "category_name": category.get("name") if category else "—",
                "default_unit": product.get("default_unit") or "—",
                "measurement_label": ", ".join(
                    _MEASUREMENT_LABELS.get(code, code) for code in measurement_codes
                )
                or "—",
                "allowed_units_label": ", ".join(allowed_units) or "—",
                "image_url": product_image_url(product, category),
            },
            "mark_icon": _product_mark(category),
            "variants": variants,
            "variant_count": len(variants),
            "add_name": add_name,
            "add_description": add_description,
            "add_errors": add_errors or [],
            "show_add_form": bool(add_errors) or bool(add_name) or bool(add_description),
            "image_field": image_form_state(
                product.get("image"),
                fallback_url=product_placeholder_url(),
            ),
        },
    )


def product_detail(request, name_id):
    db = get_db()
    ensure_indexes(db)
    product = _visible_product(db, name_id, get_current_user(request))
    return _render_product_detail(request, db, product)


@login_required
@require_POST
def product_variant_create(request, name_id):
    db = get_db()
    ensure_indexes(db)
    product = _visible_product(db, name_id, get_current_user(request))
    description = request.POST.get("description", "").strip()
    errors, name, variant_name_id, taken = _validate_variant_name(
        db, product, request.POST.get("name", "")
    )
    if taken:
        already_exists(request, "variant")
    if errors or taken:
        return _render_product_detail(
            request,
            db,
            product,
            add_name=name,
            add_description=description,
            add_errors=errors,
        )
    try:
        db.product_variants.insert_one(
            {
                "product_id": product["_id"],
                "name": name,
                "name_id": variant_name_id,
                "description": description,
                "active": resolve_active_on_create(),
            }
        )
    except DuplicateKeyError:
        already_exists(request, "variant")
        return _render_product_detail(
            request,
            db,
            product,
            add_name=name,
            add_description=description,
        )
    created(request, "Variant")
    return redirect("product_detail", name_id=product["name_id"])


@login_required
def product_variant_edit(request, name_id, variant_name_id):
    db = get_db()
    ensure_indexes(db)
    user = get_current_user(request)
    product = _visible_product(db, name_id, user)
    variant = _variant_or_404(db, product, variant_name_id)
    errors = []
    form = {
        "name": variant.get("name", ""),
        "description": variant.get("description", ""),
        "active": variant.get("active", True),
    }

    if request.method == "POST":
        form = {
            "name": request.POST.get("name", "").strip(),
            "description": request.POST.get("description", "").strip(),
            "active": request.POST.get("active") == "on",
        }
        form["active"] = resolve_active_on_edit(
            user,
            form["active"],
            variant.get("active", True),
        )
        errors, name, next_name_id, taken = _validate_variant_name(
            db,
            product,
            form["name"],
            exclude_id=variant["_id"],
        )
        form["name"] = name
        if taken:
            already_exists(request, "variant")
        if not errors and not taken:
            try:
                db.product_variants.update_one(
                    {"_id": variant["_id"], "product_id": product["_id"]},
                    {
                        "$set": {
                            "name": name,
                            "name_id": next_name_id,
                            "description": form["description"],
                            "active": form["active"],
                        }
                    },
                )
            except DuplicateKeyError:
                already_exists(request, "variant")
            else:
                updated(request, "Variant")
                return redirect("product_detail", name_id=product["name_id"])

    return render(
        request,
        "products/variant_form.html",
        {
            "product": {"name": product["name"], "name_id": product["name_id"]},
            "variant_name_id": variant["name_id"],
            "form": form,
            "errors": errors,
        },
    )


@admin_required
@require_POST
def product_variant_set_active(request, name_id, variant_name_id):
    db = get_db()
    product = _get_product_or_404(db, name_id)
    variant = _variant_or_404(db, product, variant_name_id)
    active = request.POST.get("active") == "1"
    db.product_variants.update_one(
        {"_id": variant["_id"], "product_id": product["_id"]},
        {"$set": {"active": active}},
    )
    if active:
        reactivated(request, "Variant")
    else:
        suspended(request, "Variant")
    return redirect("product_detail", name_id=product["name_id"])


@admin_required
@require_POST
def product_set_active(request, name_id):
    db = get_db()
    product = _get_product_or_404(db, name_id)
    active = request.POST.get("active") == "1"
    db.products.update_one(
        {"_id": product["_id"]},
        {"$set": {"active": active}},
    )
    if active:
        reactivated(request, "Product")
    else:
        suspended(request, "Product")
    return _list_redirect(request)
