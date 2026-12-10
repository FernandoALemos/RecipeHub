"""Recipe image resolution with neutral placeholder fallback.

Reuses core.entity_images (same stack as products) for upload / URL / clear.
"""

from __future__ import annotations

from django.templatetags.static import static

from core.entity_images import (
    SOURCE_URL,
    apply_image_update,
    empty_image,
    image_has_own,
    normalize_image_doc,
    public_image_url,
)

__all__ = [
    "empty_image",
    "ensure_image_field",
    "image_form_state",
    "image_has_own",
    "process_image_post",
    "recipe_image_url",
    "recipe_own_image_url",
    "recipe_placeholder_url",
    "recipe_upload_path",
]

RECIPE_MEDIA_ROOT = "recipes"
RECIPE_PLACEHOLDER_STATIC = "images/placeholders/recipe_default.webp"


def recipe_upload_path(recipe_name_id: str) -> str:
    safe_id = (recipe_name_id or "").strip() or "recipe"
    return f"{RECIPE_MEDIA_ROOT}/{safe_id}.webp"


def recipe_placeholder_url() -> str:
    """Neutral utensils placeholder when a recipe has no own image."""
    return static(RECIPE_PLACEHOLDER_STATIC)


def recipe_own_image_url(recipe: dict | None) -> str:
    document = recipe or {}
    return public_image_url(document.get("image"))


def recipe_image_url(recipe: dict | None) -> str:
    """Priority: recipe own image → neutral placeholder (no category fallback)."""
    own = recipe_own_image_url(recipe)
    if own:
        return own
    return recipe_placeholder_url()


def image_form_state(stored, *, fallback_url: str) -> dict:
    """Template helpers for the image management field."""
    doc = normalize_image_doc(stored)
    preview = public_image_url(doc) or fallback_url
    return {
        "image": doc,
        "image_url_value": (doc.get("url") or "") if doc.get("source") == SOURCE_URL else "",
        "has_own_image": image_has_own(doc),
        "preview_url": preview,
        "fallback_url": fallback_url,
        "is_external": doc.get("source") == SOURCE_URL,
    }


def process_image_post(
    post,
    files,
    *,
    current,
    target_relative_path: str,
    file_field: str = "image_file",
    url_field: str = "image_url",
    clear_field: str = "image_clear",
) -> tuple[dict, list[str]]:
    return apply_image_update(
        current=current,
        clear=post.get(clear_field) == "on",
        uploaded_file=files.get(file_field) if files else None,
        image_url=post.get(url_field, ""),
        target_relative_path=target_relative_path,
    )


def ensure_image_field(document: dict | None) -> dict:
    """Return a document-ready image object (empty if missing)."""
    return normalize_image_doc((document or {}).get("image"))
