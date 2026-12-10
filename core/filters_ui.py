"""Helpers to build GET filter links, active chips and sidebar choices."""

from __future__ import annotations

from collections import OrderedDict

from core.store import list_url_with_filters


LIST_FILTER_KEYS = frozenset({"ingredients", "tag"})


def group_options_alphabetically(options: list[dict]) -> list[dict]:
    """Group filter options by first letter for modal lists (A, B, …, #)."""
    buckets: dict[str, list[dict]] = {}
    for option in options:
        name = (option.get("name") or "").strip()
        letter = name[:1].upper() if name else "#"
        if not letter.isalpha():
            letter = "#"
        buckets.setdefault(letter, []).append(option)

    ordered = OrderedDict()
    for letter in sorted(buckets, key=lambda value: (value == "#", value)):
        ordered[letter] = sorted(
            buckets[letter],
            key=lambda item: (item.get("name") or "").casefold(),
        )
    return [{"letter": letter, "options": items} for letter, items in ordered.items()]


def build_filter_modal_nav(
    base_url: str,
    filters: dict,
    *,
    scalar_keys: list[str],
    list_keys: list[str] | None = None,
) -> dict:
    """JSON payload for filter_modal.js (scalars in params, multi values as lists)."""
    params = {}
    for key in scalar_keys:
        value = filters.get(key)
        if key == "status":
            params[key] = value or "all"
        elif key == "ingredient_match":
            params[key] = value or "all"
        else:
            params[key] = value or ""
    nav: dict = {"basePath": base_url, "params": params}
    for key in list_keys or []:
        nav[key] = [item for item in (filters.get(key) or []) if item]
    return nav


def filters_without_page(filters: dict) -> dict:
    return {key: value for key, value in filters.items() if key != "page"}


def with_filter_updates(filters: dict, **updates) -> dict:
    """Copy filters with updates. Empty/None clears a key. Always drops page."""
    next_filters = filters_without_page(filters)
    for key, value in updates.items():
        if value is None or value == "":
            if key == "status":
                next_filters["status"] = "all"
            elif key == "ingredient_match":
                next_filters["ingredient_match"] = "all"
            elif key in LIST_FILTER_KEYS or isinstance(next_filters.get(key), list):
                next_filters[key] = []
            elif key in next_filters:
                next_filters[key] = ""
            else:
                next_filters[key] = [] if key in LIST_FILTER_KEYS else ""
        else:
            next_filters[key] = value
    return next_filters


def filter_url(base_url: str, filters: dict, **updates) -> str:
    return list_url_with_filters(base_url, with_filter_updates(filters, **updates))


def build_choice_options(
    base_url: str,
    filters: dict,
    key: str,
    options: list[dict],
) -> list[dict]:
    """Attach selected flag + toggle URL for single-choice sidebar filters."""
    current = filters.get(key) or ""
    items = []
    for option in options:
        option_id = option["id"]
        selected = current == option_id
        items.append(
            {
                **option,
                "selected": selected,
                "url": filter_url(
                    base_url,
                    filters,
                    **{key: "" if selected else option_id},
                ),
            }
        )
    return items


def build_multi_choice_options(
    base_url: str,
    filters: dict,
    key: str,
    options: list[dict],
) -> list[dict]:
    """Attach selected flag + toggle URL for multi-select sidebar filters."""
    current = [value for value in (filters.get(key) or []) if value]
    items = []
    for option in options:
        option_id = option["id"]
        selected = option_id in current
        if selected:
            next_values = [value for value in current if value != option_id]
        else:
            next_values = [*current, option_id]
        items.append(
            {
                **option,
                "selected": selected,
                "url": filter_url(base_url, filters, **{key: next_values}),
            }
        )
    return items


def build_status_options(
    base_url: str,
    filters: dict,
    *,
    include_all: bool = True,
    all_label: str = "All",
) -> list[dict]:
    current = filters.get("status") or "all"
    choices = []
    if include_all:
        choices.append(("all", all_label))
    choices.extend([("active", "Active"), ("inactive", "Inactive")])
    items = []
    for code, label in choices:
        items.append(
            {
                "id": code,
                "name": label,
                "selected": current == code,
                "url": filter_url(base_url, filters, status=code),
            }
        )
    return items


def build_active_chips(
    base_url: str,
    filters: dict,
    *,
    category_labels: dict[str, str] | None = None,
    unit_labels: dict[str, str] | None = None,
    difficulty_labels: dict[str, str] | None = None,
    tag_labels: dict[str, str] | None = None,
    time_labels: dict[str, str] | None = None,
    ingredient_labels: dict[str, str] | None = None,
    show_status: bool = True,
) -> list[dict]:
    """Chips shown above results; each has a remove URL that clears one filter."""
    chips = []
    query = (filters.get("q") or "").strip()
    if query:
        chips.append(
            {
                "key": "q",
                "label": query,
                "remove_url": filter_url(base_url, filters, q=""),
            }
        )

    category = (filters.get("category") or "").strip()
    if category:
        label = (category_labels or {}).get(category, category.replace("_", " "))
        chips.append(
            {
                "key": "category",
                "label": label,
                "remove_url": filter_url(base_url, filters, category=""),
            }
        )

    unit = (filters.get("unit") or "").strip()
    if unit:
        label = (unit_labels or {}).get(unit, unit)
        chips.append(
            {
                "key": "unit",
                "label": label,
                "remove_url": filter_url(base_url, filters, unit=""),
            }
        )

    difficulty = (filters.get("difficulty") or "").strip()
    if difficulty:
        label = (difficulty_labels or {}).get(difficulty, difficulty)
        chips.append(
            {
                "key": "difficulty",
                "label": label,
                "remove_url": filter_url(base_url, filters, difficulty=""),
            }
        )

    for ingredient_id in filters.get("ingredients") or []:
        if not ingredient_id:
            continue
        label = (ingredient_labels or {}).get(
            ingredient_id, ingredient_id.replace("_", " ")
        )
        remaining = [
            value
            for value in (filters.get("ingredients") or [])
            if value and value != ingredient_id
        ]
        chips.append(
            {
                "key": "ingredients",
                "label": label,
                "remove_url": filter_url(base_url, filters, ingredients=remaining),
            }
        )

    if (filters.get("ingredients") or []) and filters.get("ingredient_match") == "any":
        chips.append(
            {
                "key": "ingredient_match",
                "label": "Any ingredient",
                "remove_url": filter_url(base_url, filters, ingredient_match="all"),
            }
        )

    selected_tags = filters.get("tag") or []
    if isinstance(selected_tags, str):
        selected_tags = [selected_tags] if selected_tags.strip() else []
    for tag_id in selected_tags:
        if not tag_id:
            continue
        label = (tag_labels or {}).get(tag_id, tag_id.replace("_", " "))
        remaining = [value for value in selected_tags if value and value != tag_id]
        chips.append(
            {
                "key": "tag",
                "label": label,
                "remove_url": filter_url(base_url, filters, tag=remaining),
            }
        )

    max_prep = (filters.get("max_prep") or "").strip()
    if max_prep:
        label = (time_labels or {}).get(max_prep, f"Prep ≤ {max_prep} min")
        chips.append(
            {
                "key": "max_prep",
                "label": f"Prep {label}",
                "remove_url": filter_url(base_url, filters, max_prep=""),
            }
        )

    max_cook = (filters.get("max_cook") or "").strip()
    if max_cook:
        label = (time_labels or {}).get(max_cook, f"Cook ≤ {max_cook} min")
        chips.append(
            {
                "key": "max_cook",
                "label": f"Cook {label}",
                "remove_url": filter_url(base_url, filters, max_cook=""),
            }
        )

    status = filters.get("status") or "all"
    if show_status and status in ("active", "inactive"):
        chips.append(
            {
                "key": "status",
                "label": status.capitalize(),
                "remove_url": filter_url(base_url, filters, status="all"),
            }
        )
    return chips
