"""Reorganize flat specialty products into family → variant trees.

Category stays as-is (Dairy, Flours & Starches, …). The family product holds
measurement defaults; recipes that pointed at a specialty product keep the same
amounts and are retargeted to the family + a specific variant_id.
"""

from __future__ import annotations

from core.ids import generate_name_id

# Members migrate from an existing product into a variant of the family.
# Extra variants are created when missing (no old product to absorb).
FAMILY_PLANS = [
    {
        "name": "Cheese",
        "name_id": "cheese",
        "category_name_id": "dairy",
        "description": "Cheese family for hard, soft and spreadable types",
        "measurement_types": ["mass"],
        "allowed_units": ["g", "kg"],
        "default_unit": "g",
        "members": [
            {
                "from_name_ids": ["cheddar"],
                "name": "Cheddar",
                "name_id": "cheddar",
                "description": "Hard or semi-hard cheese",
            },
            {
                "from_name_ids": ["cream_cheese"],
                "name": "Cream Cheese",
                "name_id": "cream_cheese",
                "description": "Soft spreadable cheese",
            },
            {
                "from_name_ids": ["muzzarella", "mozzarella"],
                "name": "Mozzarella",
                "name_id": "mozzarella",
                "description": "Soft, stretchy cheese",
            },
            {
                "from_name_ids": ["parmesan_cheese", "parmesan"],
                "name": "Parmesan",
                "name_id": "parmesan",
                "description": "Hard aged cheese",
            },
        ],
        "extra_variants": [
            {"name": "Gouda", "name_id": "gouda", "description": "Semi-hard cheese"},
        ],
    },
    {
        "name": "Flour",
        "name_id": "flour",
        "category_name_id": "flours_starches",
        "description": "Wheat flour family",
        "measurement_types": ["mass", "culinary_volume"],
        "allowed_units": ["g", "kg", "cup", "tbsp"],
        "default_unit": "g",
        "members": [
            {
                "from_name_ids": ["wheat_flour_000", "flour_000"],
                "name": "000",
                "name_id": "000",
                "description": "Refined wheat flour 000",
            },
            {
                "from_name_ids": ["wheat_flour_0000", "flour_0000"],
                "name": "0000",
                "name_id": "0000",
                "description": "Finely refined wheat flour 0000",
            },
        ],
        "extra_variants": [
            {
                "name": "Whole Wheat",
                "name_id": "whole_wheat",
                "description": "Whole wheat flour",
            },
            {
                "name": "Self-Rising",
                "name_id": "self_rising",
                "description": "Self-rising flour",
            },
        ],
    },
    {
        "name": "Rice",
        "name_id": "rice",
        "category_name_id": "grains_cereals",
        "description": "Uncooked rice family",
        "measurement_types": ["mass", "culinary_volume"],
        "allowed_units": ["g", "kg", "cup"],
        "default_unit": "g",
        "members": [],
        "extra_variants": [
            {"name": "Long-Grain White Rice", "name_id": "long_grain_white_rice", "description": ""},
            {"name": "Brown Rice", "name_id": "brown_rice", "description": ""},
            {"name": "Basmati Rice", "name_id": "basmati_rice", "description": ""},
            {"name": "Jasmine Rice", "name_id": "jasmine_rice", "description": ""},
            {"name": "Arborio Rice", "name_id": "arborio_rice", "description": ""},
        ],
    },
    {
        "name": "Milk",
        "name_id": "milk",
        "category_name_id": "dairy",
        "description": "Cow's milk family",
        "measurement_types": ["volume", "culinary_volume"],
        "allowed_units": ["ml", "l", "cup", "tbsp"],
        "default_unit": "ml",
        "members": [
            {
                "from_name_ids": ["whole_milk"],
                "name": "Whole Milk",
                "name_id": "whole_milk",
                "description": "Whole cow's milk",
            },
        ],
        "extra_variants": [
            {"name": "Semi-Skimmed Milk", "name_id": "semi_skimmed_milk", "description": ""},
            {"name": "Skimmed Milk", "name_id": "skimmed_milk", "description": ""},
            {"name": "High-Protein Milk", "name_id": "high_protein_milk", "description": ""},
            {"name": "Lactose-Free Milk", "name_id": "lactose_free_milk", "description": ""},
        ],
    },
    {
        "name": "Yeast",
        "name_id": "yeast",
        "category_name_id": "other",
        "description": "Baking yeast family",
        "measurement_types": ["mass"],
        "allowed_units": ["g", "tsp", "tbsp"],
        "default_unit": "g",
        "members": [
            {
                "from_name_ids": ["fresh_yeast"],
                "name": "Fresh Yeast",
                "name_id": "fresh",
                "description": "Compressed fresh yeast",
            },
            {
                "from_name_ids": ["dry_yeast", "active_dry_yeast"],
                "name": "Active Dry Yeast",
                "name_id": "active_dry",
                "description": "Active dry yeast",
            },
        ],
        "extra_variants": [
            {
                "name": "Instant Dry Yeast",
                "name_id": "instant_dry",
                "description": "Instant dry yeast",
            },
        ],
    },
]


def _find_source(db, name_ids: list[str]):
    for name_id in name_ids:
        product = db.products.find_one({"name_id": name_id})
        if product is not None:
            return product
    return None


def _ensure_family(db, plan: dict):
    category = db.product_categories.find_one({"name_id": plan["category_name_id"]})
    if category is None:
        raise ValueError(f"Missing category {plan['category_name_id']!r}")

    existing = db.products.find_one({"name_id": plan["name_id"]})
    fields = {
        "name": plan["name"],
        "name_id": plan["name_id"],
        "description": plan.get("description", ""),
        "aliases": plan.get("aliases", []),
        "category_id": category["_id"],
        "measurement_types": plan["measurement_types"],
        "allowed_units": plan["allowed_units"],
        "default_unit": plan["default_unit"],
        "active": True,
    }
    if existing is None:
        result = db.products.insert_one(fields)
        return db.products.find_one({"_id": result.inserted_id}), True
    db.products.update_one({"_id": existing["_id"]}, {"$set": fields})
    return db.products.find_one({"_id": existing["_id"]}), False


def _ensure_variant(db, family, *, name: str, name_id: str, description: str = ""):
    existing = db.product_variants.find_one(
        {"product_id": family["_id"], "name_id": name_id}
    )
    payload = {
        "product_id": family["_id"],
        "name": name,
        "name_id": name_id,
        "description": description or "",
        "active": True,
    }
    if existing is None:
        result = db.product_variants.insert_one(payload)
        return db.product_variants.find_one({"_id": result.inserted_id}), True
    db.product_variants.update_one(
        {"_id": existing["_id"]},
        {
            "$set": {
                "name": name,
                "description": description or existing.get("description", ""),
                "active": existing.get("active", True),
            }
        },
    )
    return db.product_variants.find_one({"_id": existing["_id"]}), False


def _retarget_recipes(db, old_product_id, family_id, variant_id) -> int:
    result = db.recipes.update_many(
        {"ingredients.product_id": old_product_id},
        {
            "$set": {
                "ingredients.$[item].product_id": family_id,
                "ingredients.$[item].variant_id": variant_id,
            }
        },
        array_filters=[{"item.product_id": old_product_id}],
    )
    return result.modified_count


def _delete_product_and_orphan_variants(db, product) -> None:
    db.product_variants.delete_many({"product_id": product["_id"]})
    db.products.delete_one({"_id": product["_id"]})


def reorganize_product_families(db, *, dry_run: bool = False) -> dict:
    """Apply FAMILY_PLANS. Returns a summary of actions taken or planned."""
    summary = {
        "families_created": [],
        "families_updated": [],
        "variants_created": [],
        "variants_updated": [],
        "products_migrated": [],
        "recipes_updated": 0,
        "dry_run": dry_run,
    }

    if dry_run:
        for plan in FAMILY_PLANS:
            family = db.products.find_one({"name_id": plan["name_id"]})
            if family is None:
                summary["families_created"].append(plan["name_id"])
            else:
                summary["families_updated"].append(plan["name_id"])
            for member in plan["members"]:
                source = _find_source(db, member["from_name_ids"])
                if source is not None and source.get("name_id") != plan["name_id"]:
                    summary["products_migrated"].append(source["name_id"])
                    summary["recipes_updated"] += db.recipes.count_documents(
                        {"ingredients.product_id": source["_id"]}
                    )
                summary["variants_created"].append(
                    f"{plan['name_id']}:{member['name_id']}"
                )
            for extra in plan.get("extra_variants") or []:
                summary["variants_created"].append(
                    f"{plan['name_id']}:{extra['name_id']}"
                )
        return summary

    for plan in FAMILY_PLANS:
        family, created = _ensure_family(db, plan)
        if created:
            summary["families_created"].append(plan["name_id"])
        else:
            summary["families_updated"].append(plan["name_id"])

        for member in plan["members"]:
            variant, variant_created = _ensure_variant(
                db,
                family,
                name=member["name"],
                name_id=member["name_id"],
                description=member.get("description", ""),
            )
            key = f"{plan['name_id']}:{member['name_id']}"
            if variant_created:
                summary["variants_created"].append(key)
            else:
                summary["variants_updated"].append(key)

            source = _find_source(db, member["from_name_ids"])
            if source is None:
                continue
            if source["_id"] == family["_id"]:
                continue
            changed = _retarget_recipes(
                db, source["_id"], family["_id"], variant["_id"]
            )
            summary["recipes_updated"] += changed
            summary["products_migrated"].append(source["name_id"])
            _delete_product_and_orphan_variants(db, source)

        for extra in plan.get("extra_variants") or []:
            _, variant_created = _ensure_variant(
                db,
                family,
                name=extra["name"],
                name_id=extra.get("name_id") or generate_name_id(extra["name"]),
                description=extra.get("description", ""),
            )
            key = f"{plan['name_id']}:{extra.get('name_id') or generate_name_id(extra['name'])}"
            if variant_created:
                summary["variants_created"].append(key)
            else:
                summary["variants_updated"].append(key)

        # Drop inverted "Cheese under Cheddar" style leftovers if any remain
        # attached to the family with a name_id equal to the family itself.
        db.product_variants.delete_many(
            {"product_id": family["_id"], "name_id": plan["name_id"]}
        )

    return summary
