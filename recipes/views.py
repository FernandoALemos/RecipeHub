from bson import ObjectId
from bson.errors import InvalidId
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from pymongo.errors import DuplicateKeyError

from config.mongo import get_db
from core.entity_images import normalize_image_doc
from core.ids import generate_name_id
from core.notices import already_exists, created, reactivated, suspended, updated
from core.filters_ui import (
    build_active_chips,
    build_choice_options,
    build_filter_modal_nav,
    build_multi_choice_options,
    build_status_options,
    filter_url,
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
from favorites.store import favorite_ids, is_favorite
from users.session import get_current_user
from core.store import (
    TIME_FILTER_OPTIONS,
    ensure_indexes,
    filters_are_active,
    find_by_name_id,
    ingredient_match_filter,
    list_filter_values,
    parse_max_minutes,
    request_param,
    request_param_list,
)
from users.decorators import admin_required, login_required
from users.permissions import (
    apply_guest_list_scope,
    can_manage_recipe_images,
    can_view_inactive_catalog,
    resolve_active_on_create,
)
from users.session import get_current_user

from .images import (
    empty_image,
    image_form_state,
    process_image_post,
    recipe_image_url,
    recipe_placeholder_url,
    recipe_upload_path,
)

DIFFICULTIES = [
    ("easy", "Easy"),
    ("medium", "Medium"),
    ("hard", "Hard"),
]
DIFFICULTY_LABELS = dict(DIFFICULTIES)
RECIPES_PER_PAGE = 18
SIDEBAR_VISIBLE = 8


def _parse_tags(raw: str) -> list[str]:
    seen = []
    for part in raw.split(","):
        tag = generate_name_id(part.strip())
        if tag and tag not in seen:
            seen.append(tag)
    return seen


def _parse_optional_int(raw: str, field: str, errors: list[str], minimum=0):
    value = raw.strip()
    if not value:
        return None
    try:
        number = int(value)
    except ValueError:
        errors.append(f"{field} must be a whole number.")
        return raw
    if number < minimum:
        errors.append(f"{field} must be at least {minimum}.")
        return raw
    return number


def _parse_quantity(raw: str, unit: str):
    value = raw.strip()
    if unit == "to_taste" and not value:
        return None, None
    if not value:
        return raw, "Quantity is required."
    try:
        number = float(value)
    except ValueError:
        return raw, "Quantity must be a number."
    if number <= 0:
        return raw, "Quantity must be greater than 0."
    if number.is_integer():
        return int(number), None
    return number, None


def _get_recipe_or_404(db, name_id):
    recipe = find_by_name_id(db.recipes, name_id)
    if recipe is None:
        raise Http404("Recipe not found.")
    return recipe


def _posted_variant_ids(post):
    found = []
    for raw in post.getlist("ingredient_variant_id"):
        try:
            found.append(ObjectId(raw.strip()))
        except (InvalidId, TypeError, AttributeError):
            continue
    return found


def _product_catalog(db, include_ids=None, include_variant_ids=None):
    include_ids = set(include_ids or [])
    include_variant_ids = set(include_variant_ids or [])
    options = []
    catalog = {}
    by_id = {}
    for product in db.products.find().sort("name", 1):
        is_current = product["_id"] in include_ids
        if not product.get("active", True) and not is_current:
            continue
        pid = str(product["_id"])
        label = product["name"]
        if not product.get("active", True):
            label = f"{label} (suspended)"
        options.append({"id": pid, "name": label})
        catalog[pid] = {
            "allowed_units": product.get("allowed_units", []),
            "default_unit": product.get("default_unit") or "",
            "variants": [],
        }
        by_id[product["_id"]] = product
    variants_by_id = {}
    if by_id:
        for variant in db.product_variants.find(
            {"product_id": {"$in": list(by_id)}}
        ).sort("name", 1):
            variants_by_id[variant["_id"]] = variant
            active = variant.get("active", True)
            if not active and variant["_id"] not in include_variant_ids:
                continue
            name = variant.get("name", "")
            if not active:
                name = f"{name} (suspended)"
            catalog[str(variant["product_id"])]["variants"].append(
                {"id": str(variant["_id"]), "name": name}
            )
    return options, catalog, by_id, variants_by_id


def _recipe_category_options(db, include_ids=None):
    include_ids = set(include_ids or [])
    options = []
    for item in db.recipe_categories.find().sort("name", 1):
        is_current = item["_id"] in include_ids
        if item.get("active", True) or is_current:
            label = item["name"]
            if not item.get("active", True):
                label = f"{label} (suspended)"
            options.append({"id": str(item["_id"]), "name": label})
    return options


def _empty_form():
    return {
        "name": "",
        "description": "",
        "servings": "4",
        "difficulty": "medium",
        "prep_time_minutes": "",
        "cook_time_minutes": "",
        "tags": "",
        "category_ids": [],
        "ingredients": [
            {"product_id": "", "variant_id": "", "quantity": "", "unit": "", "preparation": ""},
        ],
        "steps": [{"description": ""}],
    }


def _form_from_recipe(recipe):
    ingredients = [
        {
            "product_id": str(item.get("product_id", "")),
            "variant_id": str(item.get("variant_id") or ""),
            "quantity": "" if item.get("quantity") is None else item.get("quantity"),
            "unit": item.get("unit", ""),
            "preparation": item.get("preparation", ""),
        }
        for item in recipe.get("ingredients", [])
    ]
    steps = [
        {"description": item.get("description", "")}
        for item in recipe.get("steps", [])
    ]
    return {
        "name": recipe.get("name", ""),
        "description": recipe.get("description", ""),
        "servings": recipe.get("servings", ""),
        "difficulty": recipe.get("difficulty", "medium"),
        "prep_time_minutes": (
            "" if recipe.get("prep_time_minutes") is None else recipe.get("prep_time_minutes")
        ),
        "cook_time_minutes": (
            "" if recipe.get("cook_time_minutes") is None else recipe.get("cook_time_minutes")
        ),
        "tags": ", ".join(recipe.get("tags", [])),
        "category_ids": [str(category_id) for category_id in recipe.get("category_ids", [])],
        "ingredients": ingredients
        or [{"product_id": "", "variant_id": "", "quantity": "", "unit": "", "preparation": ""}],
        "steps": steps or [{"description": ""}],
    }


def _collect_ingredients(post, products_by_id, variants_by_id):
    errors = []
    form_rows = []
    saved = []
    product_ids = post.getlist("ingredient_product_id")
    variant_ids = post.getlist("ingredient_variant_id")
    quantities = post.getlist("ingredient_quantity")
    units = post.getlist("ingredient_unit")
    preparations = post.getlist("ingredient_preparation")
    count = max(
        len(product_ids),
        len(variant_ids),
        len(quantities),
        len(units),
        len(preparations),
        1,
    )

    for index in range(count):
        product_id = product_ids[index].strip() if index < len(product_ids) else ""
        variant_id = variant_ids[index].strip() if index < len(variant_ids) else ""
        quantity_raw = quantities[index].strip() if index < len(quantities) else ""
        unit = units[index].strip() if index < len(units) else ""
        preparation = preparations[index].strip() if index < len(preparations) else ""
        if not any((product_id, variant_id, quantity_raw, unit, preparation)):
            continue

        row = {
            "product_id": product_id,
            "variant_id": variant_id,
            "quantity": quantity_raw,
            "unit": unit,
            "preparation": preparation,
        }
        form_rows.append(row)

        product = None
        if product_id:
            try:
                product = products_by_id.get(ObjectId(product_id))
            except InvalidId:
                product = None
        if product is None:
            errors.append("Each ingredient must use an existing product.")
            continue

        variant = None
        if variant_id:
            try:
                variant = variants_by_id.get(ObjectId(variant_id))
            except InvalidId:
                variant = None
            if variant is None or variant.get("product_id") != product["_id"]:
                errors.append(f"{product['name']}: choose a variant of this product.")
                variant = None

        allowed = product.get("allowed_units", [])
        quantity, quantity_error = _parse_quantity(quantity_raw, unit)
        if quantity_error:
            errors.append(f"{product['name']}: {quantity_error}")
        if not unit:
            errors.append(f"{product['name']}: Unit is required.")
        elif unit not in allowed:
            errors.append(
                f"{product['name']}: unit '{unit}' is not allowed. "
                f"Use one of: {', '.join(allowed)}."
            )
        elif quantity_error is None and (not variant_id or variant is not None):
            ingredient = {
                "product_id": product["_id"],
                "quantity": quantity,
                "unit": unit,
                "preparation": preparation,
            }
            if variant is not None:
                ingredient["variant_id"] = variant["_id"]
            saved.append(ingredient)

    if not form_rows:
        form_rows = [
            {"product_id": "", "variant_id": "", "quantity": "", "unit": "", "preparation": ""}
        ]
        errors.append("Add at least one ingredient.")
    return form_rows, saved, errors


def _collect_steps(post):
    errors = []
    form_rows = []
    saved = []
    for description in post.getlist("step_description"):
        text = description.strip()
        if not text:
            continue
        form_rows.append({"description": text})
        saved.append({"step_number": len(saved) + 1, "description": text})
    if not form_rows:
        form_rows = [{"description": ""}]
        errors.append("Add at least one step.")
    return form_rows, saved, errors


def _collect_categories(post, db):
    errors = []
    selected = []
    saved = []
    for raw in post.getlist("category_ids"):
        value = raw.strip()
        if not value:
            continue
        selected.append(value)
        try:
            category = db.recipe_categories.find_one({"_id": ObjectId(value)})
        except InvalidId:
            category = None
        if category is None:
            errors.append("Selected recipe category was not found.")
        else:
            saved.append(category["_id"])
    if not saved and not errors:
        errors.append("Select at least one recipe category.")
    return selected, saved, errors


def _process_recipe_post(request, db, products_by_id, variants_by_id, exclude_id=None):
    form = _empty_form()
    form["name"] = request.POST.get("name", "").strip()
    form["description"] = request.POST.get("description", "").strip()
    form["servings"] = request.POST.get("servings", "").strip()
    form["difficulty"] = request.POST.get("difficulty", "").strip()
    form["prep_time_minutes"] = request.POST.get("prep_time_minutes", "").strip()
    form["cook_time_minutes"] = request.POST.get("cook_time_minutes", "").strip()
    form["tags"] = request.POST.get("tags", "").strip()
    form["category_ids"], category_ids, category_errors = _collect_categories(request.POST, db)
    form["ingredients"], ingredients, ingredient_errors = _collect_ingredients(
        request.POST,
        products_by_id,
        variants_by_id,
    )
    form["steps"], steps, step_errors = _collect_steps(request.POST)

    errors = []
    errors.extend(category_errors)
    errors.extend(ingredient_errors)
    errors.extend(step_errors)

    name_id = generate_name_id(form["name"])
    name_taken = False
    if not form["name"]:
        errors.append("Name is required.")
    if not name_id:
        errors.append("Name could not be converted into a unique name_id.")
    elif find_by_name_id(db.recipes, name_id, exclude_id=exclude_id):
        name_taken = True

    servings = _parse_optional_int(form["servings"], "Servings", errors, minimum=1)
    if form["servings"] == "":
        errors.append("Servings is required.")
    prep_time = _parse_optional_int(form["prep_time_minutes"], "Prep time", errors)
    cook_time = _parse_optional_int(form["cook_time_minutes"], "Cook time", errors)
    if form["difficulty"] not in DIFFICULTY_LABELS:
        errors.append("Difficulty is required.")

    document = None
    if not errors and not name_taken and isinstance(servings, int):
        document = {
            "name": form["name"],
            "name_id": name_id,
            "description": form["description"],
            "servings": servings,
            "category_ids": category_ids,
            "ingredients": ingredients,
            "steps": steps,
            "prep_time_minutes": prep_time if isinstance(prep_time, int) else None,
            "cook_time_minutes": cook_time if isinstance(cook_time, int) else None,
            "difficulty": form["difficulty"],
            "tags": _parse_tags(form["tags"]),
        }
    return form, errors, document, name_taken


def _recipe_form_page(
    form,
    errors,
    heading,
    submit_label,
    product_options,
    product_catalog,
    category_options,
    is_edit=False,
    name_id="",
    back_url="",
    back_label="Back to list",
    image_field=None,
):
    if image_field is None:
        image_field = image_form_state(
            empty_image(),
            fallback_url=recipe_placeholder_url(),
        )
    return {
        "form": form,
        "errors": errors,
        "heading": heading,
        "submit_label": submit_label,
        "difficulties": DIFFICULTIES,
        "product_options": product_options,
        "product_catalog": product_catalog,
        "category_options": category_options,
        "is_edit": is_edit,
        "name_id": name_id,
        "back_url": back_url,
        "back_label": back_label,
        "image_field": image_field,
    }


def _recipe_image_field(stored) -> dict:
    return image_form_state(
        stored,
        fallback_url=recipe_placeholder_url(),
    )


def _apply_recipe_image(request, *, current, name_id: str):
    """Process upload/URL/clear for a recipe when the user may manage images."""
    user = get_current_user(request)
    if not can_manage_recipe_images(user):
        return normalize_image_doc(current), []
    return process_image_post(
        request.POST,
        request.FILES,
        current=current,
        target_relative_path=recipe_upload_path(name_id),
    )


def _minutes_label(value):
    if value is None or value == "":
        return "—"
    return f"{value} min"


def _step_number(step, index):
    return step.get("step_number") or step.get("order") or index + 1


def _format_quantity_display(quantity, unit: str) -> str:
    if quantity is None or quantity == "":
        if unit == "to_taste":
            return "to taste"
        return "—"
    if isinstance(quantity, float) and quantity.is_integer():
        quantity = int(quantity)
    unit_label = (unit or "").strip()
    if not unit_label or unit_label == "to_taste":
        return str(quantity)
    return f"{quantity} {unit_label}"


def _split_step_description(raw: str) -> tuple[str, str]:
    text = (raw or "").strip()
    if not text:
        return "", ""
    if "\n\n" in text:
        title, _, body = text.partition("\n\n")
        return title.strip(), body.strip()
    return "", text


def _decorate_recipe(recipe, db):
    categories = {item["_id"]: item for item in db.recipe_categories.find()}
    products = {item["_id"]: item for item in db.products.find()}
    variant_ids = [
        item.get("variant_id")
        for item in recipe.get("ingredients", [])
        if item.get("variant_id")
    ]
    variants = {}
    if variant_ids:
        variants = {
            item["_id"]: item
            for item in db.product_variants.find({"_id": {"$in": variant_ids}})
        }
    names = [
        categories[category_id]["name"]
        for category_id in recipe.get("category_ids", [])
        if category_id in categories
    ]
    ingredients = []
    for item in recipe.get("ingredients", []):
        product = products.get(item.get("product_id"))
        variant = variants.get(item.get("variant_id"))
        if item.get("variant_id") and variant is None:
            variant_label = "Unavailable"
        elif variant:
            variant_label = variant.get("name", "")
        else:
            variant_label = ""
        quantity = item.get("quantity")
        unit = item.get("unit", "")
        product_name = product["name"] if product else "—"
        # Keep "Any compatible variant" in storage semantics, but hide it in the UI.
        if variant_label and variant_label != "Any compatible variant":
            display_name = f"{product_name} ({variant_label})"
        else:
            display_name = product_name
        ingredients.append(
            {
                "product_name": product_name,
                "display_name": display_name,
                "variant_label": variant_label or "",
                "quantity": quantity,
                "quantity_base": quantity if isinstance(quantity, (int, float)) else None,
                "unit": unit,
                "quantity_label": _format_quantity_display(quantity, unit),
                "preparation": item.get("preparation", "") or "—",
            }
        )
    steps = sorted(
        (
            {
                "step_number": _step_number(item, index),
                "description": item.get("description", ""),
                "title": _split_step_description(item.get("description", ""))[0],
                "body": _split_step_description(item.get("description", ""))[1],
            }
            for index, item in enumerate(recipe.get("steps", []))
        ),
        key=lambda item: item["step_number"],
    )
    prep = recipe.get("prep_time_minutes")
    cook = recipe.get("cook_time_minutes")
    total_minutes = None
    if isinstance(prep, int) or isinstance(cook, int):
        total_minutes = (prep or 0) + (cook or 0)
    servings = recipe.get("servings")
    try:
        servings_base = int(servings)
    except (TypeError, ValueError):
        servings_base = 1 if servings not in (None, "") else 1
    if servings_base < 1:
        servings_base = 1
    difficulty = recipe.get("difficulty") or ""
    return {
        **recipe,
        "category_names": ", ".join(names) if names else "—",
        "category_line": " • ".join(names) if names else "—",
        "active": recipe.get("active", True),
        "difficulty_label": DIFFICULTY_LABELS.get(difficulty, difficulty or "—"),
        "difficulty_code": difficulty,
        "prep_time_label": _minutes_label(prep),
        "cook_time_label": _minutes_label(cook),
        "total_time_label": _minutes_label(total_minutes),
        "servings_base": servings_base,
        "servings_label": f"{servings_base} people" if servings_base != 1 else "1 person",
        "image_url": recipe_image_url(recipe),
        "ingredient_rows": ingredients,
        "step_rows": steps,
        "tag_labels": recipe.get("tags", []),
    }


def _list_redirect(request):
    filters = _recipe_list_filters(request)
    return redirect(
        list_url_with_page(
            reverse("recipe_list"),
            filters,
            page_number(request),
        )
    )


def _recipe_list_filters(request):
    filters = list_filter_values(
        request,
        "category",
        "difficulty",
        "max_prep",
        "max_cook",
    )
    ingredients = request_param_list(request, "ingredients")
    legacy = request_param(request, "ingredient")
    if legacy and legacy not in ingredients:
        ingredients.append(legacy)
    filters["ingredients"] = ingredients
    filters["tag"] = request_param_list(request, "tag")
    filters["ingredient_match"] = ingredient_match_filter(request)
    return filters


def _recipes_mongo_query(db, filters: dict, products_by_name_id: dict) -> dict:
    """Push recipe list filters into MongoDB so skip/limit stay correct."""
    clauses: list[dict] = []

    status_clause = status_mongo_clause(filters.get("status") or "all")
    if status_clause:
        clauses.append(status_clause)

    query_text = (filters.get("q") or "").strip()
    if query_text:
        pattern = escape_regex(query_text)
        clauses.append({"name": {"$regex": pattern, "$options": "i"}})

    if filters.get("difficulty"):
        clauses.append({"difficulty": filters["difficulty"]})

    selected_tags = [tag for tag in (filters.get("tag") or []) if tag]
    if selected_tags:
        clauses.append({"tags": {"$all": selected_tags}})

    category_name_id = (filters.get("category") or "").strip()
    if category_name_id:
        category = db.recipe_categories.find_one({"name_id": category_name_id})
        if category is None:
            clauses.append({"_id": {"$exists": False}})
        else:
            clauses.append({"category_ids": category["_id"]})

    max_prep = parse_max_minutes(filters.get("max_prep"))
    if max_prep is not None:
        # $gte: 0 excludes null/missing (Mongo would otherwise match null on $lte).
        clauses.append({"prep_time_minutes": {"$lte": max_prep, "$gte": 0}})

    max_cook = parse_max_minutes(filters.get("max_cook"))
    if max_cook is not None:
        clauses.append({"cook_time_minutes": {"$lte": max_cook, "$gte": 0}})

    selected_ingredients = filters.get("ingredients") or []
    if selected_ingredients:
        product_ids = [
            products_by_name_id[name_id]["_id"]
            for name_id in selected_ingredients
            if name_id in products_by_name_id
        ]
        if len(product_ids) != len(selected_ingredients):
            clauses.append({"_id": {"$exists": False}})
        elif filters.get("ingredient_match") == "any":
            clauses.append({"ingredients.product_id": {"$in": product_ids}})
        else:
            for product_id in product_ids:
                clauses.append({"ingredients.product_id": product_id})

    return combine_mongo_clauses(clauses)


def recipe_list(request):
    db = get_db()
    current_user = get_current_user(request)
    filters = apply_guest_list_scope(current_user, _recipe_list_filters(request))
    list_url = reverse("recipe_list")
    show_status_filter = can_view_inactive_catalog(current_user)
    categories = {item["_id"]: item for item in db.recipe_categories.find()}
    products_by_name_id = {
        item["name_id"]: item
        for item in db.products.find()
        if item.get("name_id")
    }
    category_options = [
        {"id": item["name_id"], "name": item["name"]}
        for item in db.recipe_categories.find().sort("name", 1)
    ]
    ingredient_options = [
        {"id": item["name_id"], "name": item["name"]}
        for item in db.products.find().sort("name", 1)
        if item.get("active", True)
    ]
    known_ingredient_ids = {item["id"] for item in ingredient_options}
    # Keep suspended products that are already selected so chips stay visible.
    for name_id in filters["ingredients"]:
        if name_id in known_ingredient_ids:
            continue
        product = products_by_name_id.get(name_id)
        if product:
            ingredient_options.append(
                {"id": product["name_id"], "name": f"{product['name']} (suspended)"}
            )
            known_ingredient_ids.add(name_id)
    filters["ingredients"] = [
        name_id for name_id in filters["ingredients"] if name_id in known_ingredient_ids
    ]
    tag_ids = sorted(tag for tag in db.recipes.distinct("tags") if tag)
    tag_options = [{"id": tag, "name": tag.replace("_", " ")} for tag in tag_ids]
    if filters["difficulty"] and filters["difficulty"] not in DIFFICULTY_LABELS:
        filters["difficulty"] = ""
    known_tag_ids = set(tag_ids)
    filters["tag"] = [
        tag_id for tag_id in (filters.get("tag") or []) if tag_id in known_tag_ids
    ]
    known_times = {code for code, _ in TIME_FILTER_OPTIONS}
    if filters["max_prep"] and filters["max_prep"] not in known_times:
        filters["max_prep"] = ""
    if filters["max_cook"] and filters["max_cook"] not in known_times:
        filters["max_cook"] = ""

    url_filters = dict(filters)
    if not show_status_filter:
        url_filters["status"] = "all"

    difficulty_options = [{"id": code, "name": label} for code, label in DIFFICULTIES]
    time_options = [{"id": code, "name": label} for code, label in TIME_FILTER_OPTIONS]
    match_options = [
        {
            "id": "all",
            "name": "All ingredients",
            "selected": url_filters.get("ingredient_match") != "any",
            "url": filter_url(list_url, url_filters, ingredient_match="all"),
        },
        {
            "id": "any",
            "name": "Any ingredient",
            "selected": url_filters.get("ingredient_match") == "any",
            "url": filter_url(list_url, url_filters, ingredient_match="any"),
        },
    ]

    pagination = paginate_collection(
        db.recipes,
        _recipes_mongo_query(db, filters, products_by_name_id),
        sort=[("name", 1)],
        page=page_number(request),
        per_page=RECIPES_PER_PAGE,
        base_url=list_url,
        filters=url_filters,
    )
    saved_recipes = favorite_ids(db, get_current_user(request), "recipe")
    items = []
    for recipe in pagination["items"]:
        recipe_categories = [
            categories[category_id]
            for category_id in recipe.get("category_ids", [])
            if category_id in categories
        ]
        names = [item["name"] for item in recipe_categories]
        prep = recipe.get("prep_time_minutes")
        cook = recipe.get("cook_time_minutes")
        total_minutes = None
        if isinstance(prep, int) or isinstance(cook, int):
            total_minutes = (prep or 0) + (cook or 0)
        items.append(
            {
                **recipe,
                "category_names": ", ".join(names) if names else "—",
                "primary_category": names[0] if names else "—",
                "difficulty_label": DIFFICULTY_LABELS.get(
                    recipe.get("difficulty"), recipe.get("difficulty") or "—"
                ),
                "time_label": f"{total_minutes} min" if total_minutes else "—",
                "servings_label": (
                    recipe.get("servings") if recipe.get("servings") not in (None, "") else "—"
                ),
                "image_url": recipe_image_url(recipe),
                "active": recipe.get("active", True),
                "id": str(recipe["_id"]),
                "is_favorite": str(recipe["_id"]) in saved_recipes,
            }
        )

    category_labels = {item["id"]: item["name"] for item in category_options}
    ingredient_labels = {item["id"]: item["name"] for item in ingredient_options}
    tag_labels = {item["id"]: item["name"] for item in tag_options}
    time_labels = {code: label for code, label in TIME_FILTER_OPTIONS}
    filter_nav = build_filter_modal_nav(
        list_url,
        url_filters,
        scalar_keys=[
            "q",
            "category",
            "difficulty",
            "max_prep",
            "max_cook",
            "status",
            "ingredient_match",
        ],
        list_keys=["ingredients", "tag"],
    )
    category_filter_options = build_choice_options(
        list_url, url_filters, "category", category_options
    )
    ingredient_filter_options = build_multi_choice_options(
        list_url, url_filters, "ingredients", ingredient_options
    )
    tag_filter_options = build_multi_choice_options(
        list_url, url_filters, "tag", tag_options
    )

    return render(
        request,
        "recipes/list.html",
        {
            "recipes": items,
            "filters": url_filters,
            "filters_active": filters_are_active(url_filters),
            "clear_url": list_url,
            "search_placeholder": "Search recipes…",
            "category_filter_options": category_filter_options,
            "category_modal_groups": group_options_alphabetically(
                category_filter_options
            ),
            "difficulty_filter_options": build_choice_options(
                list_url, url_filters, "difficulty", difficulty_options
            ),
            "ingredient_filter_options": ingredient_filter_options,
            "ingredient_modal_groups": group_options_alphabetically(
                ingredient_filter_options
            ),
            "filter_nav": filter_nav,
            "match_filter_options": match_options,
            "tag_filter_options": tag_filter_options,
            "tag_modal_groups": group_options_alphabetically(tag_filter_options),
            "max_prep_filter_options": build_choice_options(
                list_url, url_filters, "max_prep", time_options
            ),
            "max_cook_filter_options": build_choice_options(
                list_url, url_filters, "max_cook", time_options
            ),
            "status_filter_options": (
                build_status_options(list_url, url_filters) if show_status_filter else []
            ),
            "active_filter_chips": build_active_chips(
                list_url,
                url_filters,
                category_labels=category_labels,
                difficulty_labels=DIFFICULTY_LABELS,
                tag_labels=tag_labels,
                time_labels=time_labels,
                ingredient_labels=ingredient_labels,
                show_status=show_status_filter,
            ),
            "sidebar_visible": SIDEBAR_VISIBLE,
            "pagination": pagination,
        },
    )

def recipe_detail(request, name_id):
    db = get_db()
    recipe = _get_recipe_or_404(db, name_id)
    if not recipe.get("active", True) and not can_view_inactive_catalog(
        get_current_user(request)
    ):
        raise Http404("Recipe not found.")
    recipe = _decorate_recipe(recipe, db)
    recipe["id"] = str(recipe["_id"])
    recipe["is_favorite"] = is_favorite(db, get_current_user(request), "recipe", recipe["_id"])
    return render(request, "recipes/detail.html", {"recipe": recipe})


@login_required
def recipe_create(request):
    db = get_db()
    ensure_indexes(db)
    include_variants = _posted_variant_ids(request.POST) if request.method == "POST" else []
    product_options, product_catalog, products_by_id, variants_by_id = _product_catalog(
        db,
        include_variant_ids=include_variants,
    )
    category_options = _recipe_category_options(db)
    errors = []
    form = _empty_form()
    current_image = empty_image()

    if request.method == "POST":
        form, errors, document, name_taken = _process_recipe_post(
            request,
            db,
            products_by_id,
            variants_by_id,
        )
        if name_taken:
            already_exists(request, "recipe")
        if document is not None:
            next_image, image_errors = _apply_recipe_image(
                request,
                current=current_image,
                name_id=document["name_id"],
            )
            errors.extend(image_errors)
            if not image_errors:
                user = get_current_user(request)
                try:
                    db.recipes.insert_one(
                        {
                            **document,
                            "image": next_image or empty_image(),
                            "active": resolve_active_on_create(),
                            "user_id": user["_id"] if user else None,
                        }
                    )
                except DuplicateKeyError:
                    already_exists(request, "recipe")
                else:
                    created(request, "Recipe")
                    return redirect("recipe_list")
            current_image = next_image

    return render(
        request,
        "recipes/form.html",
        _recipe_form_page(
            form,
            errors,
            heading="Add recipe",
            submit_label="Create recipe",
            product_options=product_options,
            product_catalog=product_catalog,
            category_options=category_options,
            back_url=reverse("recipe_list"),
            image_field=_recipe_image_field(current_image),
        ),
    )


@login_required
def recipe_edit(request, name_id):
    db = get_db()
    ensure_indexes(db)
    recipe = _get_recipe_or_404(db, name_id)
    include_products = [item.get("product_id") for item in recipe.get("ingredients", [])]
    include_variants = [
        item.get("variant_id")
        for item in recipe.get("ingredients", [])
        if item.get("variant_id")
    ]
    if request.method == "POST":
        include_variants.extend(_posted_variant_ids(request.POST))
    product_options, product_catalog, products_by_id, variants_by_id = _product_catalog(
        db,
        include_ids=include_products,
        include_variant_ids=include_variants,
    )
    category_options = _recipe_category_options(db, include_ids=recipe.get("category_ids", []))
    errors = []
    form = _form_from_recipe(recipe)
    current_image = recipe.get("image")

    if request.method == "POST":
        form, errors, document, name_taken = _process_recipe_post(
            request,
            db,
            products_by_id,
            variants_by_id,
            exclude_id=recipe["_id"],
        )
        if name_taken:
            already_exists(request, "recipe")
        if document is not None:
            next_image, image_errors = _apply_recipe_image(
                request,
                current=current_image,
                name_id=document["name_id"],
            )
            errors.extend(image_errors)
            if not image_errors:
                try:
                    # Active is never edited here; only admin set_active may change it.
                    db.recipes.update_one(
                        {"_id": recipe["_id"]},
                        {
                            "$set": {
                                **document,
                                "image": next_image or empty_image(),
                                "active": recipe.get("active", True),
                            }
                        },
                    )
                except DuplicateKeyError:
                    already_exists(request, "recipe")
                else:
                    updated(request, "Recipe")
                    return redirect("recipe_detail", name_id=document["name_id"])
            current_image = next_image

    return render(
        request,
        "recipes/form.html",
        _recipe_form_page(
            form,
            errors,
            heading=f"Edit {recipe['name']}",
            submit_label="Save recipe",
            product_options=product_options,
            product_catalog=product_catalog,
            category_options=category_options,
            is_edit=True,
            name_id=recipe["name_id"],
            back_url=reverse("recipe_detail", args=[recipe["name_id"]]),
            back_label="Back to recipe",
            image_field=_recipe_image_field(current_image),
        ),
    )


@admin_required
@require_POST
def recipe_set_active(request, name_id):
    db = get_db()
    recipe = _get_recipe_or_404(db, name_id)
    active = request.POST.get("active") == "1"
    db.recipes.update_one(
        {"_id": recipe["_id"]},
        {"$set": {"active": active}},
    )
    if active:
        reactivated(request, "Recipe")
    else:
        suspended(request, "Recipe")
    return _list_redirect(request)
