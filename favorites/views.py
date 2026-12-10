from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from config.mongo import get_db
from core.store import ensure_indexes
from products.images import product_image_url
from recipes.images import recipe_image_url
from users.decorators import login_required
from users.session import get_current_user

from .store import (
    TARGET_TYPES,
    favorite_ids,
    parse_target_id,
    target_exists,
    toggle_favorite,
)


def _recipe_card(recipe, categories) -> dict:
    names = [
        categories[category_id]["name"]
        for category_id in recipe.get("category_ids", [])
        if category_id in categories
    ]
    prep = recipe.get("prep_time_minutes")
    cook = recipe.get("cook_time_minutes")
    total = None
    if isinstance(prep, int) or isinstance(cook, int):
        total = (prep or 0) + (cook or 0)
    difficulty = recipe.get("difficulty") or ""
    servings = recipe.get("servings")
    if servings in (None, ""):
        servings_label = "—"
    elif servings == 1:
        servings_label = "1 serving"
    else:
        servings_label = f"{servings} servings"
    return {
        "id": str(recipe["_id"]),
        "name": recipe.get("name") or "Recipe",
        "name_id": recipe.get("name_id") or "",
        "image_url": recipe_image_url(recipe),
        "time_label": f"{total} min" if total else "—",
        "difficulty_label": difficulty.replace("_", " ").title() if difficulty else "—",
        "servings_label": servings_label,
        "category_name": names[0] if names else "—",
        "is_favorite": True,
    }


def _product_card(product, categories) -> dict:
    category = categories.get(product.get("category_id"))
    return {
        "id": str(product["_id"]),
        "name": product.get("name") or "Product",
        "name_id": product.get("name_id") or "",
        "image_url": product_image_url(product, category),
        "category_name": category["name"] if category else "—",
        "is_favorite": True,
    }


@login_required
@require_GET
def favorite_list(request):
    user = get_current_user(request)
    db = get_db()
    ensure_indexes(db)
    tab = (request.GET.get("tab") or "recipes").strip().lower()
    if tab not in {"recipes", "products"}:
        tab = "recipes"

    recipe_ids = favorite_ids(db, user, "recipe")
    product_ids = favorite_ids(db, user, "product")

    recipes = []
    if recipe_ids:
        from bson import ObjectId

        categories = {item["_id"]: item for item in db.recipe_categories.find()}
        documents = list(
            db.recipes.find({"_id": {"$in": [ObjectId(item) for item in recipe_ids]}})
        )
        documents.sort(key=lambda item: (item.get("name") or "").lower())
        recipes = [_recipe_card(recipe, categories) for recipe in documents]

    products = []
    if product_ids:
        from bson import ObjectId

        categories = {item["_id"]: item for item in db.product_categories.find()}
        documents = list(
            db.products.find({"_id": {"$in": [ObjectId(item) for item in product_ids]}})
        )
        documents.sort(key=lambda item: (item.get("name") or "").lower())
        products = [_product_card(product, categories) for product in documents]

    return render(
        request,
        "favorites/list.html",
        {
            "tab": tab,
            "recipes": recipes,
            "products": products,
            "recipe_count": len(recipes),
            "product_count": len(products),
        },
    )


@require_POST
def favorite_toggle(request):
    user = get_current_user(request)
    wants_json = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    if user is None:
        if wants_json:
            return JsonResponse({"login_required": True}, status=401)
        return redirect(f"/login/?next={request.path}")

    target_type = (request.POST.get("target_type") or "").strip()
    target_id = parse_target_id(request.POST.get("target_id"))
    if target_type not in TARGET_TYPES or target_id is None:
        raise Http404("Favorite target not found.")

    db = get_db()
    ensure_indexes(db)
    if not target_exists(db, target_type, target_id):
        raise Http404("Favorite target not found.")

    favorite = toggle_favorite(db, user, target_type, target_id)
    if wants_json:
        return JsonResponse({"favorite": favorite, "target_type": target_type, "target_id": str(target_id)})

    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or "/favorites/"
    if not str(next_url).startswith("/") or str(next_url).startswith("//"):
        next_url = "/favorites/"
    return redirect(next_url)
