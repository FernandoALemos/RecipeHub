"""Category card images: media overrides, static recipe library, placeholders."""

from pathlib import Path

from django.conf import settings
from django.templatetags.static import static

PRODUCT_IMAGE_ROOT = "product_categories"
RECIPE_IMAGE_ROOT = "recipe_categories"
PRODUCT_DEFAULT_STATIC = "images/placeholders/product_category_default.webp"
RECIPE_DEFAULT_STATIC = "images/placeholders/recipe_category_default.webp"
RECIPE_STATIC_LIBRARY = "images/recipe_categories"


def media_category_dir(kind: str = "products") -> Path:
    root = PRODUCT_IMAGE_ROOT if kind == "products" else RECIPE_IMAGE_ROOT
    return Path(settings.MEDIA_ROOT) / root


def _image_root(kind: str) -> str:
    return PRODUCT_IMAGE_ROOT if kind == "products" else RECIPE_IMAGE_ROOT


def _default_static(kind: str) -> str:
    return PRODUCT_DEFAULT_STATIC if kind == "products" else RECIPE_DEFAULT_STATIC


def known_media_category_images(kind: str = "products") -> frozenset[str]:
    folder = media_category_dir(kind)
    if not folder.exists():
        return frozenset()
    root = _image_root(kind)
    return frozenset(f"{root}/{path.name}" for path in folder.glob("*.webp"))


def known_static_recipe_images() -> frozenset[str]:
    """name_id values that have a baked-in static recipe category photo."""
    candidates = [
        Path(settings.BASE_DIR) / "core" / "static" / RECIPE_STATIC_LIBRARY,
    ]
    static_root = getattr(settings, "STATIC_ROOT", None) or ""
    if static_root:
        candidates.append(Path(static_root) / RECIPE_STATIC_LIBRARY)

    names: set[str] = set()
    for folder in candidates:
        if folder.is_dir():
            names.update(path.stem for path in folder.glob("*.webp"))
    return frozenset(names)


def recipe_static_image_path(name_id: str) -> str:
    safe_id = (name_id or "").strip()
    if safe_id and safe_id in known_static_recipe_images():
        return f"{RECIPE_STATIC_LIBRARY}/{safe_id}.webp"
    return ""


def available_category_images(kind: str, *, name_id: str = "") -> list[dict]:
    """Library choices for the category form selector."""
    if kind == "recipes":
        auto_path = recipe_static_image_path(name_id)
        default_preview = static(auto_path or RECIPE_DEFAULT_STATIC)
        default_label = "Automatic (by name_id)" if auto_path else "Default"
    else:
        default_preview = static(PRODUCT_DEFAULT_STATIC)
        default_label = "Default"

    choices = [
        {
            "value": "",
            "label": default_label,
            "preview_url": default_preview,
        }
    ]
    folder = media_category_dir(kind)
    if not folder.exists():
        return choices

    root = _image_root(kind)
    for path in sorted(folder.glob("*.webp")):
        value = f"{root}/{path.name}"
        choices.append(
            {
                "value": value,
                "label": path.stem.replace("_", " ").title(),
                "preview_url": f"{settings.MEDIA_URL}{value}",
            }
        )
    return choices


def available_product_category_images() -> list[dict]:
    """Backwards-compatible alias for product category form choices."""
    return available_category_images("products")


def default_image_for_name_id(name_id: str, *, kind: str = "products") -> str:
    """Prefer a matching media override; otherwise empty (auto/static placeholder)."""
    safe_id = (name_id or "").strip()
    if safe_id:
        candidate = f"{_image_root(kind)}/{safe_id}.webp"
        if candidate in known_media_category_images(kind):
            return candidate
    return ""


def normalize_category_image(
    raw: str,
    *,
    name_id: str = "",
    kind: str = "products",
) -> str:
    """Return a valid media path, or empty string for auto/default imagery."""
    value = (raw or "").strip().replace("\\", "/")
    if value.startswith("images/"):
        value = value[len("images/") :]
    empty_aliases = {
        "",
        "product_categories/default.webp",
        "recipe_categories/default.webp",
        "placeholders/category_default.webp",
        "placeholders/product_category_default.webp",
        "placeholders/recipe_category_default.webp",
    }
    if value in empty_aliases:
        return ""
    if value in known_media_category_images(kind):
        return value
    return default_image_for_name_id(name_id, kind=kind)


def category_image_url(kind: str, category: dict | None = None, *, name_id: str = "") -> str:
    """Public URL for a category card image.

    Priority:
    1. Custom media override stored on the document
    2. For recipes: static library file matching name_id
    3. Kind-specific placeholder
    """
    document = category or {}
    resolved_name_id = document.get("name_id") or name_id
    image = normalize_category_image(
        document.get("image", ""),
        name_id=resolved_name_id,
        kind=kind,
    )
    if image:
        return f"{settings.MEDIA_URL}{image}"

    if kind == "recipes":
        static_path = recipe_static_image_path(resolved_name_id)
        if static_path:
            return static(static_path)
        return static(RECIPE_DEFAULT_STATIC)

    return static(PRODUCT_DEFAULT_STATIC)


def category_card_image(kind: str, category: dict | None = None, *, name_id: str = "") -> str:
    """Backwards-compatible name used by older call sites."""
    return category_image_url(kind, category, name_id=name_id)
