"""Active products and variants for shopping-list item forms."""


def product_catalog(db, include_ids=None, include_variant_ids=None):
    include_ids = set(include_ids or [])
    include_variant_ids = set(include_variant_ids or [])
    options = []
    catalog = {}
    by_id = {}
    for product in db.products.find().sort("name", 1):
        is_current = product["_id"] in include_ids
        if not product.get("active", True) and not is_current:
            continue
        pid = str(product["_id"])
        label = product["name"]
        if not product.get("active", True):
            label = f"{label} (suspended)"
        options.append({"id": pid, "name": label})
        catalog[pid] = {
            "allowed_units": list(product.get("allowed_units") or []),
            "default_unit": product.get("default_unit") or "",
            "variants": [],
        }
        by_id[product["_id"]] = product

    variants_by_id = {}
    if by_id:
        for variant in db.product_variants.find(
            {"product_id": {"$in": list(by_id)}}
        ).sort("name", 1):
            variants_by_id[variant["_id"]] = variant
            active = variant.get("active", True)
            if not active and variant["_id"] not in include_variant_ids:
                continue
            name = variant.get("name", "")
            if not active:
                name = f"{name} (suspended)"
            catalog[str(variant["product_id"])]["variants"].append(
                {"id": str(variant["_id"]), "name": name}
            )
    return options, catalog, by_id, variants_by_id
