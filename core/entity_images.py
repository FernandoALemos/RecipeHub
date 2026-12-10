"""Reusable catalog image storage: local media uploads and external URLs.

MongoDB shape (products, variants, and later recipes):

    {
        "source": "upload" | "url" | null,
        "path": "products/apple.webp" | null,
        "url": "https://..." | null
    }

Legacy string values ("products/x.webp" or "https://...") are accepted on read
and normalized to the object form.
"""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings

ALLOWED_UPLOAD_CONTENT_TYPES = frozenset(
    {
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/webp",
        "image/gif",
    }
)
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
TARGET_MAX_EDGE = 1600
WEBP_QUALITY = 82

SOURCE_UPLOAD = "upload"
SOURCE_URL = "url"

_HTTP_URL_RE = re.compile(r"^https?://", re.IGNORECASE)


def empty_image() -> dict:
    return {"source": None, "path": None, "url": None}


def is_external_image_url(value: str) -> bool:
    return bool(_HTTP_URL_RE.match((value or "").strip()))


def normalize_media_path(raw: str) -> str:
    """Return a clean relative media path, or empty string."""
    value = (raw or "").strip().replace("\\", "/")
    if not value or is_external_image_url(value):
        return ""
    if value.startswith("/media/"):
        value = value[len("/media/") :]
    elif value.startswith("media/"):
        value = value[len("media/") :]
    if ".." in value.split("/"):
        return ""
    if not value.lower().endswith((".webp", ".jpg", ".jpeg", ".png", ".gif")):
        return ""
    return value


def normalize_external_url(raw: str) -> str:
    value = (raw or "").strip()
    if not is_external_image_url(value):
        return ""
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    return value


def image_from_upload_path(path: str) -> dict:
    clean = normalize_media_path(path)
    if not clean:
        return empty_image()
    return {"source": SOURCE_UPLOAD, "path": clean, "url": None}


def image_from_external_url(url: str) -> dict:
    clean = normalize_external_url(url)
    if not clean:
        return empty_image()
    return {"source": SOURCE_URL, "path": None, "url": clean}


def normalize_image_doc(raw) -> dict:
    """Normalize any stored image value to the canonical object."""
    if raw is None or raw == "":
        return empty_image()

    if isinstance(raw, str):
        value = raw.strip()
        if not value:
            return empty_image()
        if is_external_image_url(value):
            return image_from_external_url(value)
        return image_from_upload_path(value)

    if not isinstance(raw, dict):
        return empty_image()

    source = raw.get("source")
    path = normalize_media_path(raw.get("path") or "")
    url = normalize_external_url(raw.get("url") or "")

    if source == SOURCE_UPLOAD and path:
        return {"source": SOURCE_UPLOAD, "path": path, "url": None}
    if source == SOURCE_URL and url:
        return {"source": SOURCE_URL, "path": None, "url": url}

    # Recover from partially filled legacy/partial objects.
    if path:
        return {"source": SOURCE_UPLOAD, "path": path, "url": None}
    if url:
        return {"source": SOURCE_URL, "path": None, "url": url}
    return empty_image()


def image_has_own(raw) -> bool:
    doc = normalize_image_doc(raw)
    return doc.get("source") in {SOURCE_UPLOAD, SOURCE_URL}


def serialize_image_doc(raw) -> dict | None:
    """Export helper: omit empty images; otherwise return the object."""
    doc = normalize_image_doc(raw)
    if not image_has_own(doc):
        return None
    return doc


def public_image_url(raw) -> str:
    """Turn a stored image value into a browser URL (or empty)."""
    doc = normalize_image_doc(raw)
    if doc["source"] == SOURCE_URL and doc.get("url"):
        return doc["url"]
    if doc["source"] == SOURCE_UPLOAD and doc.get("path"):
        media_url = settings.MEDIA_URL or "/media/"
        if not media_url.endswith("/"):
            media_url = f"{media_url}/"
        return f"{media_url}{doc['path']}"
    return ""


def media_path_for(raw) -> Path | None:
    doc = normalize_image_doc(raw)
    if doc["source"] != SOURCE_UPLOAD or not doc.get("path"):
        return None
    return Path(settings.MEDIA_ROOT) / doc["path"]


def delete_local_image(raw) -> None:
    path = media_path_for(raw)
    if path is None:
        return
    try:
        if path.is_file():
            path.unlink()
    except OSError:
        pass
    parent = path.parent
    try:
        if (
            parent.is_dir()
            and parent != Path(settings.MEDIA_ROOT)
            and not any(parent.iterdir())
        ):
            parent.rmdir()
    except OSError:
        pass


def _load_pillow_image(uploaded_file):
    from PIL import Image, UnidentifiedImageError

    uploaded_file.seek(0)
    try:
        image = Image.open(uploaded_file)
        image.load()
    except UnidentifiedImageError as exc:
        raise ValueError("The uploaded file is not a valid image.") from exc
    if image.mode == "RGBA":
        background = Image.new("RGB", image.size, (255, 255, 255))
        background.paste(image, mask=image.split()[-1])
        return background
    if image.mode != "RGB":
        return image.convert("RGB")
    return image


def _fit_max_edge(image, max_edge: int = TARGET_MAX_EDGE):
    from PIL import Image

    width, height = image.size
    longest = max(width, height)
    if longest <= max_edge:
        return image
    scale = max_edge / float(longest)
    size = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
    return image.resize(size, Image.Resampling.LANCZOS)


def save_uploaded_image(uploaded_file, relative_path: str) -> str:
    """Validate, convert to WebP, write under MEDIA_ROOT, return relative path."""
    content_type = (getattr(uploaded_file, "content_type", "") or "").lower()
    if content_type and content_type not in ALLOWED_UPLOAD_CONTENT_TYPES:
        raise ValueError("Only JPG, PNG, WEBP, or GIF images are allowed.")

    size = getattr(uploaded_file, "size", None)
    if size is not None and size > MAX_UPLOAD_BYTES:
        raise ValueError("Image must be 5 MB or smaller.")

    relative = normalize_media_path(relative_path)
    if not relative:
        candidate = (relative_path or "").strip().replace("\\", "/")
        if ".." in candidate.split("/") or not candidate:
            raise ValueError("Invalid media path for upload.")
        relative = candidate
    if not relative.lower().endswith(".webp"):
        relative = Path(relative).with_suffix(".webp").as_posix()
    if ".." in relative.split("/"):
        raise ValueError("Invalid media path for upload.")

    image = _load_pillow_image(uploaded_file)
    image = _fit_max_edge(image)

    destination = Path(settings.MEDIA_ROOT) / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    buffer = BytesIO()
    image.save(buffer, format="WEBP", quality=WEBP_QUALITY, method=6)
    destination.write_bytes(buffer.getvalue())
    return relative


def apply_image_update(
    *,
    current,
    clear: bool,
    uploaded_file,
    image_url: str,
    target_relative_path: str,
) -> tuple[dict, list[str]]:
    """Apply clear / upload / URL rules. Returns (next_image_doc, errors)."""
    current_doc = normalize_image_doc(current)
    errors: list[str] = []

    if clear:
        delete_local_image(current_doc)
        return empty_image(), errors

    has_upload = bool(uploaded_file) and getattr(uploaded_file, "size", None) not in (
        None,
        0,
    )
    if has_upload:
        try:
            next_path = save_uploaded_image(uploaded_file, target_relative_path)
        except ValueError as exc:
            errors.append(str(exc))
            return current_doc, errors
        if current_doc["source"] == SOURCE_UPLOAD and current_doc.get("path") != next_path:
            delete_local_image(current_doc)
        return image_from_upload_path(next_path), errors

    url_value = (image_url or "").strip()
    if url_value:
        next_doc = image_from_external_url(url_value)
        if not image_has_own(next_doc):
            errors.append("Image URL must start with http:// or https://.")
            return current_doc, errors
        if current_doc["source"] == SOURCE_UPLOAD:
            delete_local_image(current_doc)
        return next_doc, errors

    return current_doc, errors
