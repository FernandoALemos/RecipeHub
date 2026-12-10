"""Build shopping-list items from a meal plan.

Walks every day and every meal in the plan. Compatible units (g/kg, ml/l)
are merged; culinary units stay separate. Distinct variants stay separate.
"""

from __future__ import annotations

from bson import ObjectId

from .documents import new_item_id

# Preferred storage unit → factor to convert into that unit.
_MASS = {"g": 1.0, "kg": 1000.0}
_VOLUME = {"ml": 1.0, "l": 1000.0}
_COMPATIBLE = {
    "g": ("mass", _MASS),
    "kg": ("mass", _MASS),
    "ml": ("volume", _VOLUME),
    "l": ("volume", _VOLUME),
}


def _as_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _scale_factor(planned_servings, recipe_servings) -> float:
    planned = _as_float(planned_servings)
    base = _as_float(recipe_servings)
    if planned is None or planned <= 0:
        return 1.0
    if base is None or base <= 0:
        return 1.0
    return planned / base


def _normalize_amount(quantity, unit: str):
    """Return (base_amount, family, factors) or None when unit is not mergeable."""
    info = _COMPATIBLE.get((unit or "").strip().lower())
    if info is None:
        return None
    family, factors = info
    amount = _as_float(quantity)
    if amount is None:
        return None
    factor = factors.get((unit or "").strip().lower())
    if factor is None:
        return None
    return amount * factor, family, factors


def _display_quantity(base_amount: float, factors: dict) -> tuple[float, str]:
    """Pick a readable unit for the merged base amount."""
    # Prefer the larger unit when the value is at least 1 in that unit.
    ordered = sorted(factors.items(), key=lambda item: item[1], reverse=True)
    for unit, factor in ordered:
        if factor > 1 and base_amount >= factor:
            value = base_amount / factor
            return _clean_number(value), unit
    # Smallest unit (factor 1).
    small = min(factors.items(), key=lambda item: item[1])
    return _clean_number(base_amount / small[1]), small[0]


def _clean_number(value: float):
    rounded = round(value, 3)
    if abs(rounded - round(rounded)) < 1e-9:
        return int(round(rounded))
    return rounded


def _group_key(product_id, variant_id, unit: str, quantity):
    normalized = _normalize_amount(quantity, unit)
    if normalized is not None:
        _base, family, _factors = normalized
        return ("compat", str(product_id), str(variant_id or ""), family)
    return ("exact", str(product_id), str(variant_id or ""), (unit or "").strip().lower(), quantity is None)


def _product_label(product) -> str:
    if not product:
        return "Product"
    return product.get("name") or "Product"


def _variant_label(variant, *, has_variant_id: bool) -> str:
    if has_variant_id and variant is None:
        return "Unavailable"
    if variant:
        return variant.get("name") or ""
    return ""


def collect_plan_meals(plan: dict) -> list[dict]:
    """Every meal on every day. Empty days contribute nothing."""
    meals = []
    for day in plan.get("days") or []:
        for meal in day.get("meals") or []:
            recipe_id = meal.get("recipe_id")
            if recipe_id is None:
                continue
            meals.append(meal)
    return meals


def build_items_from_meal_plan(db, plan: dict) -> list[dict]:
    meals = collect_plan_meals(plan)
    recipe_ids = [meal["recipe_id"] for meal in meals]
    recipes = {
        recipe["_id"]: recipe
        for recipe in db.recipes.find({"_id": {"$in": recipe_ids}})
    }

    product_ids = set()
    variant_ids = set()
    for recipe in recipes.values():
        for ingredient in recipe.get("ingredients") or []:
            if ingredient.get("product_id"):
                product_ids.add(ingredient["product_id"])
            if ingredient.get("variant_id"):
                variant_ids.add(ingredient["variant_id"])

    products = {
        product["_id"]: product
        for product in db.products.find({"_id": {"$in": list(product_ids)}})
    }
    variants = {
        variant["_id"]: variant
        for variant in db.product_variants.find({"_id": {"$in": list(variant_ids)}})
    }

    groups: dict[tuple, dict] = {}
    for meal in meals:
        recipe = recipes.get(meal.get("recipe_id"))
        if recipe is None:
            continue
        factor = _scale_factor(meal.get("servings"), recipe.get("servings"))
        for ingredient in recipe.get("ingredients") or []:
            product_id = ingredient.get("product_id")
            if product_id is None:
                continue
            product = products.get(product_id)
            variant_id = ingredient.get("variant_id")
            variant = variants.get(variant_id) if variant_id else None
            unit = (ingredient.get("unit") or "").strip()
            raw_qty = _as_float(ingredient.get("quantity"))
            scaled_qty = None if raw_qty is None else raw_qty * factor

            key = _group_key(product_id, variant_id, unit, scaled_qty)
            bucket = groups.get(key)
            if bucket is None:
                bucket = {
                    "product_id": product_id,
                    "variant_id": variant_id,
                    "product_name": _product_label(product),
                    "variant_name": _variant_label(variant, has_variant_id=bool(variant_id)),
                    "unit": unit,
                    "quantity": scaled_qty,
                    "compat_base": None,
                    "compat_factors": None,
                    "purchased": False,
                }
                normalized = _normalize_amount(scaled_qty, unit)
                if normalized is not None:
                    base, _family, factors = normalized
                    bucket["compat_base"] = base
                    bucket["compat_factors"] = factors
                groups[key] = bucket
                continue

            if bucket["compat_base"] is not None and scaled_qty is not None:
                normalized = _normalize_amount(scaled_qty, unit)
                if normalized is not None:
                    bucket["compat_base"] += normalized[0]
            elif bucket["quantity"] is not None and scaled_qty is not None and (
                (bucket["unit"] or "").lower() == unit.lower()
            ):
                bucket["quantity"] = _clean_number(float(bucket["quantity"]) + scaled_qty)

    items = []
    for bucket in groups.values():
        if bucket["compat_base"] is not None and bucket["compat_factors"] is not None:
            quantity, unit = _display_quantity(bucket["compat_base"], bucket["compat_factors"])
        else:
            quantity = (
                None if bucket["quantity"] is None else _clean_number(float(bucket["quantity"]))
            )
            unit = bucket["unit"]
        items.append(
            {
                "item_id": new_item_id(),
                "product_id": bucket["product_id"],
                "variant_id": bucket["variant_id"],
                "product_name": bucket["product_name"],
                "variant_name": bucket["variant_name"],
                "quantity": quantity,
                "unit": unit,
                "purchased": False,
            }
        )

    items.sort(
        key=lambda item: (
            (item.get("product_name") or "").lower(),
            (item.get("variant_name") or "").lower(),
            (item.get("unit") or "").lower(),
        )
    )
    return items


def format_list_name_from_plan(plan: dict) -> str:
    name = (plan.get("name") or "").strip() or "Meal plan"
    return f"{name} groceries"[:80]
