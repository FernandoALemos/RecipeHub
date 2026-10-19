"""Server-side pagination helpers for MongoDB list views.

Uses skip/limit so Mongo returns only the current page, not the full collection.
"""

from __future__ import annotations

import math
import re
from typing import Any

from core.store import list_url_with_filters, request_param


DEFAULT_PER_PAGE = 10


def combine_mongo_clauses(clauses: list[dict]) -> dict:
    if not clauses:
        return {}
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


def status_mongo_clause(status: str) -> dict | None:
    """Match catalog active/inactive, treating missing active as True."""
    if status == "active":
        return {"$or": [{"active": True}, {"active": {"$exists": False}}]}
    if status == "inactive":
        return {"active": False}
    return None


def page_number(request, *, default: int = 1) -> int:
    raw = request_param(request, "page", str(default))
    try:
        page = int(raw)
    except (TypeError, ValueError):
        return default
    return page if page >= 1 else default


def list_url_with_page(base_url: str, filters: dict, page: int | None = None) -> str:
    """Build a list URL keeping filters and optional page (>1 only)."""
    params = {key: value for key, value in filters.items() if key != "page"}
    if page is not None and page > 1:
        params["page"] = str(page)
    return list_url_with_filters(base_url, params)


def pagination_window(current: int, total_pages: int, *, radius: int = 2) -> list[int | None]:
    """Return page numbers with None as an ellipsis marker."""
    if total_pages <= 0:
        return []
    if total_pages <= 10:
        return list(range(1, total_pages + 1))

    pages: set[int] = {1, total_pages}
    for number in range(current - radius, current + radius + 1):
        if 1 <= number <= total_pages:
            pages.add(number)

    ordered = sorted(pages)
    window: list[int | None] = []
    previous = None
    for number in ordered:
        if previous is not None and number - previous > 1:
            window.append(None)
        window.append(number)
        previous = number
    return window


def escape_regex(value: str) -> str:
    return re.escape(value or "")


def paginate_collection(
    collection,
    query: dict,
    *,
    sort: list[tuple[str, int]] | None = None,
    page: int = 1,
    per_page: int = DEFAULT_PER_PAGE,
    base_url: str = "",
    filters: dict | None = None,
) -> dict[str, Any]:
    """Run count + find(query).sort().skip().limit() and build pagination context."""
    per_page = max(1, int(per_page))
    total = collection.count_documents(query)
    total_pages = max(1, math.ceil(total / per_page)) if total else 1
    current = min(max(1, int(page)), total_pages)
    skip = (current - 1) * per_page

    cursor = collection.find(query)
    if sort:
        cursor = cursor.sort(sort)
    items = list(cursor.skip(skip).limit(per_page))

    filters = filters or {}
    page_items = []
    for number in pagination_window(current, total_pages):
        if number is None:
            page_items.append({"ellipsis": True})
        else:
            page_items.append(
                {
                    "number": number,
                    "url": list_url_with_page(base_url, filters, number),
                    "current": number == current,
                }
            )

    return {
        "items": items,
        "page": current,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "has_previous": current > 1,
        "has_next": current < total_pages,
        "previous_url": (
            list_url_with_page(base_url, filters, current - 1) if current > 1 else None
        ),
        "next_url": (
            list_url_with_page(base_url, filters, current + 1)
            if current < total_pages
            else None
        ),
        "first_url": list_url_with_page(base_url, filters, 1),
        "last_url": list_url_with_page(base_url, filters, total_pages),
        "pages": page_items,
        "show": total_pages > 1,
    }
