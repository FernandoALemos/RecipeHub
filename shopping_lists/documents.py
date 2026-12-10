from datetime import date, datetime, timezone

from bson import ObjectId

ACTIVE = "active"
ARCHIVED = "archived"
SOURCE_MANUAL = "manual"
SOURCE_MEAL_PLAN = "meal_plan"
SUGGESTED_LIST_NAME = "My Shopping List"


def utc_now():
    return datetime.now(timezone.utc)


def status_label(status: str) -> str:
    return "Archived" if status == ARCHIVED else "Active"


def progress_from_items(items: list) -> dict:
    total = len(items or [])
    purchased = sum(1 for item in items or [] if item.get("purchased"))
    percent = int(round((purchased / total) * 100)) if total else 0
    if total == 0 or purchased == 0:
        kind = "idle"
        label = "Not Started"
    elif purchased >= total:
        kind = "done"
        label = "Completed"
    else:
        kind = "progress"
        label = "In Progress"
    return {
        "purchased": purchased,
        "total": total,
        "percent": percent,
        "progress_label": label,
        "progress_kind": kind,
        "progress_text": f"{purchased} of {total} item{'s' if total != 1 else ''} purchased",
    }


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


def format_list_date(value) -> str:
    if isinstance(value, datetime):
        value = value.date()
    if not isinstance(value, date):
        return ""
    return f"{FULL_MONTHS[value.month - 1]} {value.day}, {value.year}"


def source_label(document: dict) -> str:
    if document.get("source") == SOURCE_MEAL_PLAN:
        plan_name = (document.get("meal_plan_name") or "").strip()
        if plan_name:
            return f"Generated from {plan_name}"
        return "Generated from a meal plan"
    return "Manual shopping list"


def build_shopping_list_document(
    *,
    user_id,
    name: str,
    source: str = SOURCE_MANUAL,
    meal_plan_id=None,
    meal_plan_name: str = "",
    items=None,
    now=None,
) -> dict:
    stamp = now or utc_now()
    document = {
        "user_id": user_id,
        "name": name.strip(),
        "source": source,
        "meal_plan_id": meal_plan_id,
        "status": ACTIVE,
        "items": list(items or []),
        "created_at": stamp,
        "updated_at": stamp,
    }
    if source == SOURCE_MEAL_PLAN:
        document["meal_plan_name"] = (meal_plan_name or "").strip()
    return document


def present_shopping_list(document: dict) -> dict:
    progress = progress_from_items(document.get("items") or [])
    source = document.get("source", SOURCE_MANUAL)
    return {
        "id": str(document["_id"]),
        "name": document.get("name", ""),
        "status": document.get("status", ACTIVE),
        "status_label": status_label(document.get("status", ACTIVE)),
        "source": source,
        "source_label": source_label(document),
        "from_meal_plan": source == SOURCE_MEAL_PLAN and document.get("meal_plan_id") is not None,
        "meal_plan_id": str(document["meal_plan_id"]) if document.get("meal_plan_id") else "",
        **progress,
    }


def present_list_item(item: dict) -> dict:
    product_name = item.get("product_name") or "Product"
    variant_name = item.get("variant_name") or ""
    if item.get("variant_id") and variant_name:
        display_name = f"{product_name} — {variant_name}"
    elif variant_name:
        display_name = f"{product_name} — {variant_name}"
    else:
        display_name = product_name
    quantity = item.get("quantity")
    unit = item.get("unit") or ""
    if quantity is None:
        amount = unit or "—"
    else:
        amount = f"{quantity} {unit}".strip()
    return {
        "item_id": str(item.get("item_id") or ""),
        "product_id": str(item.get("product_id") or ""),
        "variant_id": str(item.get("variant_id") or ""),
        "product_name": product_name,
        "variant_name": variant_name,
        "display_name": display_name,
        "quantity": "" if quantity is None else quantity,
        "unit": unit,
        "amount": amount,
        "purchased": bool(item.get("purchased")),
    }


def new_item_id() -> ObjectId:
    return ObjectId()
