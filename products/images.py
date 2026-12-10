"""Product and variant image resolution with neutral placeholder fallback."""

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

# Re-exports for views/tests.
__all__ = [
    "empty_image",
    "ensure_image_field",
    "image_form_state",
    "image_has_own",
    "process_image_post",
    "product_image_url",
    "product_own_image_url",
    "product_placeholder_url",
    "product_upload_path",
    "variant_image_url",
    "variant_own_image_url",
    "variant_upload_path",
]

PRODUCT_MEDIA_ROOT = "products"
PRODUCT_PLACEHOLDER_STATIC = "images/placeholders/product_default.webp"


def product_upload_path(product_name_id: str) -> str:
    safe_id = (product_name_id or "").strip() or "product"
    return f"{PRODUCT_MEDIA_ROOT}/{safe_id}.webp"


def variant_upload_path(product_name_id: str, variant_name_id: str) -> str:
    product_id = (product_name_id or "").strip() or "product"
    variant_id = (variant_name_id or "").strip() or "variant"
    return f"{PRODUCT_MEDIA_ROOT}/{product_id}/{variant_id}.webp"


def product_placeholder_url() -> str:
    """Neutral placeholder when a product/variant has no own image."""
    return static(PRODUCT_PLACEHOLDER_STATIC)


def product_own_image_url(product: dict | None) -> str:
    document = product or {}
    return public_image_url(document.get("image"))


def product_image_url(product: dict | None, category: dict | None = None) -> str:
    """Priority: product own image → neutral placeholder.

    Category images are intentionally not used as product defaults.
    The unused ``category`` argument is kept for call-site compatibility.
    """
    del category  # not used for product defaults
    own = product_own_image_url(product)
    if own:
        return own
    return product_placeholder_url()


def variant_own_image_url(variant: dict | None) -> str:
    document = variant or {}
    return public_image_url(document.get("image"))


def variant_image_url(
    variant: dict | None,
    product: dict | None = None,
    category: dict | None = None,
) -> str:
    """Priority: variant → product → neutral placeholder."""
    own = variant_own_image_url(variant)
    if own:
        return own
    return product_image_url(product, category)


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
