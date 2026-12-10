"""Parse and build embedded shopping-list items."""

from bson import ObjectId
from bson.errors import InvalidId

from .documents import new_item_id


def empty_item_form():
    return {
        "product_id": "",
        "variant_id": "",
        "quantity": "",
        "unit": "",
    }


def form_from_item(item: dict) -> dict:
    quantity = item.get("quantity")
    return {
        "product_id": str(item.get("product_id") or ""),
        "variant_id": str(item.get("variant_id") or ""),
        "quantity": "" if quantity is None else str(quantity),
        "unit": item.get("unit") or "",
    }


def parse_quantity(raw: str):
    value = (raw or "").strip()
    if not value:
        return None, "Quantity is required."
    try:
        number = float(value)
    except ValueError:
        return None, "Quantity must be a number."
    if number < 0:
        return None, "Quantity cannot be negative."
    if abs(number - round(number)) < 1e-9:
        return int(round(number)), None
    return round(number, 3), None


def find_item(items: list, raw_item_id: str):
    raw = (raw_item_id or "").strip()
    if not raw:
        return None, -1
    try:
        oid = ObjectId(raw)
    except (InvalidId, TypeError):
        oid = None
    for index, item in enumerate(items or []):
        current = item.get("item_id")
        if current == oid or str(current) == raw:
            return item, index
    return None, -1


def build_item_from_post(post, products_by_id, variants_by_id, *, existing=None):
    form = {
        "product_id": (post.get("product_id") or "").strip(),
        "variant_id": (post.get("variant_id") or "").strip(),
        "quantity": (post.get("quantity") or "").strip(),
        "unit": (post.get("unit") or "").strip(),
    }
    errors = []
    product = None
    variant = None

    if not form["product_id"]:
        errors.append("Choose a product.")
    else:
        try:
            product = products_by_id.get(ObjectId(form["product_id"]))
        except (InvalidId, TypeError):
            product = None
        if product is None:
            errors.append("Product not found.")

    if product is not None and form["variant_id"]:
        try:
            variant = variants_by_id.get(ObjectId(form["variant_id"]))
        except (InvalidId, TypeError):
            variant = None
        if variant is None or variant.get("product_id") != product["_id"]:
            errors.append("Choose a variant that belongs to that product.")
            variant = None

    quantity, quantity_error = parse_quantity(form["quantity"])
    if quantity_error:
        errors.append(quantity_error)

    allowed = list(product.get("allowed_units") or []) if product else []
    if product is not None:
        if not form["unit"]:
            errors.append("Unit is required.")
        elif allowed and form["unit"] not in allowed:
            errors.append("Unit is not allowed for that product.")

    if errors:
        return form, None, errors

    item = {
        "item_id": (existing or {}).get("item_id") or new_item_id(),
        "product_id": product["_id"],
        "variant_id": variant["_id"] if variant else None,
        "product_name": product.get("name") or "Product",
        "variant_name": (variant.get("name") if variant else "") or "",
        "quantity": quantity,
        "unit": form["unit"],
        "purchased": bool((existing or {}).get("purchased")),
    }
    return form, item, []
