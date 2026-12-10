"""Profile avatar images: local upload only (no external URLs)."""

from __future__ import annotations

from core.entity_images import (
    apply_image_update,
    empty_image,
    image_has_own,
    normalize_image_doc,
    public_image_url,
)

__all__ = [
    "empty_image",
    "image_has_own",
    "process_profile_image_post",
    "profile_avatar_state",
    "profile_image_url",
    "profile_upload_path",
]

USER_MEDIA_ROOT = "users"


def profile_upload_path(user_id: str) -> str:
    safe_id = (user_id or "").strip() or "user"
    return f"{USER_MEDIA_ROOT}/{safe_id}.webp"


def profile_image_url(user: dict | None) -> str:
    document = user or {}
    return public_image_url(document.get("image"))


def _registered_name_parts(user: dict | None) -> tuple[str, str]:
    document = user or {}
    first = (document.get("first_name") or "").strip()
    last = (document.get("last_name") or "").strip()
    return first, last


def profile_initials(user: dict | None) -> str:
    first, last = _registered_name_parts(user)
    if first and last:
        return f"{first[0]}{last[0]}".upper()
    if first:
        return first[:2].upper()
    if last:
        return last[:2].upper()
    return ""


def profile_avatar_state(user: dict | None) -> dict:
    """Resolve avatar display mode: custom | initials | generic."""
    document = user or {}
    image_doc = normalize_image_doc(document.get("image"))
    own_url = public_image_url(image_doc)
    if own_url:
        return {
            "mode": "custom",
            "url": own_url,
            "initials": profile_initials(document),
            "has_own_image": True,
            "image": image_doc,
        }

    initials = profile_initials(document)
    if initials:
        return {
            "mode": "initials",
            "url": "",
            "initials": initials,
            "has_own_image": False,
            "image": image_doc,
        }

    return {
        "mode": "generic",
        "url": "",
        "initials": "",
        "has_own_image": False,
        "image": image_doc,
    }


def process_profile_image_post(
    post,
    files,
    *,
    current,
    target_relative_path: str,
    file_field: str = "image_file",
    clear_field: str = "image_clear",
) -> tuple[dict, list[str]]:
    """Upload or clear a profile image. External URLs are ignored."""
    return apply_image_update(
        current=current,
        clear=post.get(clear_field) == "on",
        uploaded_file=files.get(file_field) if files else None,
        image_url="",
        target_relative_path=target_relative_path,
    )
