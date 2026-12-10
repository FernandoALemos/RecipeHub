from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo.errors import DuplicateKeyError

TARGET_TYPES = ("recipe", "product")


def utc_now():
    return datetime.now(timezone.utc)


def favorite_ids(db, user, target_type: str) -> set[str]:
    if user is None or target_type not in TARGET_TYPES:
        return set()
    return {
        str(document["target_id"])
        for document in db.favorites.find(
            {"user_id": user["_id"], "target_type": target_type},
            {"target_id": 1},
        )
    }


def is_favorite(db, user, target_type: str, target_id) -> bool:
    if user is None or target_id is None:
        return False
    return (
        db.favorites.find_one(
            {
                "user_id": user["_id"],
                "target_type": target_type,
                "target_id": target_id,
            },
            {"_id": 1},
        )
        is not None
    )


def parse_target_id(raw: str):
    try:
        return ObjectId(str(raw or "").strip())
    except (InvalidId, TypeError):
        return None


def target_exists(db, target_type: str, target_id) -> bool:
    if target_type == "recipe":
        return db.recipes.find_one({"_id": target_id}, {"_id": 1}) is not None
    if target_type == "product":
        return db.products.find_one({"_id": target_id}, {"_id": 1}) is not None
    return False


def toggle_favorite(db, user, target_type: str, target_id) -> bool:
    query = {
        "user_id": user["_id"],
        "target_type": target_type,
        "target_id": target_id,
    }
    existing = db.favorites.find_one(query, {"_id": 1})
    if existing is not None:
        db.favorites.delete_one({"_id": existing["_id"], "user_id": user["_id"]})
        return False
    try:
        db.favorites.insert_one({**query, "created_at": utc_now()})
    except DuplicateKeyError:
        return True
    return True
