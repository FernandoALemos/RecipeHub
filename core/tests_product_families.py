from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.test import Client, TestCase

from config.mongo import get_db
from core.product_families import reorganize_product_families
from core.store import ensure_indexes
from users.documents import build_user_document

ZZ_FAMILY_PLANS = [
    {
        "name": "ZZ Family Cheese",
        "name_id": "zz_family_cheese",
        "category_name_id": "dairy",
        "description": "Test cheese family",
        "measurement_types": ["mass"],
        "allowed_units": ["g", "kg"],
        "default_unit": "g",
        "members": [
            {
                "from_name_ids": ["zz_family_cheddar"],
                "name": "Cheddar",
                "name_id": "cheddar",
                "description": "Hard or semi-hard cheese",
            },
            {
                "from_name_ids": ["zz_family_cream_cheese"],
                "name": "Cream Cheese",
                "name_id": "cream_cheese",
                "description": "Soft spreadable cheese",
            },
        ],
        "extra_variants": [
            {"name": "Gouda", "name_id": "gouda", "description": "Semi-hard cheese"},
        ],
    }
]


class ProductFamilyReorganizationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()
        self._password = "ComplexPassphrase99"
        self.db.users.insert_one(
            build_user_document(
                username="zz_family_admin",
                email="zz_family_admin@example.com",
                password_hash=make_password(self._password),
                role="admin",
            )
        )
        self.client.post(
            "/login/",
            {"identifier": "zz_family_admin", "password": self._password},
        )
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        doughs = self.db.recipe_categories.find_one({"name_id": "doughs"})
        for name in ("ZZ Family Cheddar", "ZZ Family Cream Cheese"):
            self.client.post(
                "/products/create/",
                {
                    "name": name,
                    "category_id": str(dairy["_id"]),
                    "measurement_types": ["mass"],
                    "allowed_units": ["g", "kg"],
                    "default_unit": "g",
                },
            )
        cheddar = self.db.products.find_one({"name_id": "zz_family_cheddar"})
        self.db.product_variants.insert_one(
            {
                "product_id": cheddar["_id"],
                "name": "Cheese",
                "name_id": "cheese",
                "active": True,
            }
        )
        self.db.recipes.insert_one(
            {
                "name": "ZZ Family Burger",
                "name_id": "zz_family_burger",
                "description": "",
                "servings": 1,
                "category_ids": [doughs["_id"]] if doughs else [],
                "ingredients": [
                    {
                        "product_id": cheddar["_id"],
                        "quantity": 80,
                        "unit": "g",
                        "preparation": "",
                    }
                ],
                "steps": [{"step_number": 1, "description": "Cook."}],
                "difficulty": "easy",
                "tags": [],
                "active": True,
            }
        )

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        self.db.recipes.delete_many({"name_id": {"$regex": r"^zz_family_"}})
        products = list(
            self.db.products.find({"name_id": {"$regex": r"^zz_family_"}}, {"_id": 1})
        )
        if products:
            self.db.product_variants.delete_many(
                {"product_id": {"$in": [item["_id"] for item in products]}}
            )
        self.db.products.delete_many({"name_id": {"$regex": r"^zz_family_"}})
        self.db.users.delete_many({"username": {"$regex": r"^zz_family_"}})

    def test_migration_moves_cheddar_under_cheese_and_keeps_recipe_amount(self):
        with patch("core.product_families.FAMILY_PLANS", ZZ_FAMILY_PLANS):
            summary = reorganize_product_families(self.db)
        self.assertIn("zz_family_cheese", summary["families_created"])
        self.assertIn("zz_family_cheddar", summary["products_migrated"])
        self.assertIn("zz_family_cream_cheese", summary["products_migrated"])
        self.assertIsNone(self.db.products.find_one({"name_id": "zz_family_cheddar"}))
        cheese = self.db.products.find_one({"name_id": "zz_family_cheese"})
        self.assertIsNotNone(cheese)
        cheddar_variant = self.db.product_variants.find_one(
            {"product_id": cheese["_id"], "name_id": "cheddar"}
        )
        self.assertEqual(cheddar_variant["description"], "Hard or semi-hard cheese")
        self.assertIsNotNone(
            self.db.product_variants.find_one(
                {"product_id": cheese["_id"], "name_id": "gouda"}
            )
        )
        recipe = self.db.recipes.find_one({"name_id": "zz_family_burger"})
        ingredient = recipe["ingredients"][0]
        self.assertEqual(ingredient["product_id"], cheese["_id"])
        self.assertEqual(ingredient["variant_id"], cheddar_variant["_id"])
        self.assertEqual(ingredient["quantity"], 80)
        self.assertEqual(ingredient["unit"], "g")
