import json
from pathlib import Path

from bson import ObjectId
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.test import Client, TestCase

from config.mongo import get_db
from core.ids import generate_name_id
from core.store import ensure_indexes
from users.documents import build_user_document


class NameIdTests(TestCase):
    def test_generate_name_id_examples(self):
        self.assertEqual(generate_name_id("Apple"), "apple")
        self.assertEqual(generate_name_id("Black Pepper"), "black_pepper")
        self.assertEqual(generate_name_id("Olive Oil"), "olive_oil")
        self.assertEqual(generate_name_id("Fish & Seafood"), "fish_seafood")
        self.assertEqual(generate_name_id("Flours & Starches"), "flours_starches")
        self.assertEqual(generate_name_id("Limón"), "limon")
        self.assertEqual(generate_name_id("Ají Molido"), "aji_molido")
        self.assertEqual(generate_name_id("BLACK PEPPER"), "black_pepper")
        self.assertEqual(generate_name_id("Black  Pepper"), "black_pepper")


class CatalogPersistenceTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup_hardening()
        self._password = "ComplexPassphrase99"
        self.db.users.insert_one(
            build_user_document(
                username="zz_catalog_admin",
                email="zz_catalog_admin@example.com",
                password_hash=make_password(self._password),
                role="admin",
            )
        )
        login = self.client.post(
            "/login/",
            {"identifier": "zz_catalog_admin", "password": self._password},
        )
        self.assertEqual(login.status_code, 302)

    def tearDown(self):
        self._cleanup_hardening()

    def _cleanup_hardening(self):
        self.db.product_categories.delete_many({"name_id": {"$regex": r"^zz_"}})
        self.db.recipe_categories.delete_many({"name_id": {"$regex": r"^zz_"}})
        zz_products = list(
            self.db.products.find({"name_id": {"$regex": r"^zz_"}}, {"_id": 1})
        )
        if zz_products:
            self.db.product_variants.delete_many(
                {"product_id": {"$in": [item["_id"] for item in zz_products]}}
            )
        self.db.products.delete_many({"name_id": {"$regex": r"^zz_"}})
        self.db.recipes.delete_many({"name_id": {"$regex": r"^zz_"}})
        self.db.users.delete_many(
            {
                "$or": [
                    {"username": {"$regex": r"^zz_"}},
                    {"email": {"$regex": r"^zz_"}},
                ]
            }
        )

    def test_create_category_saves_name_id(self):
        response = self.client.post(
            "/categories/products/create/",
            {
                "name": "ZZ Hardening Test",
                "description": "Temporary category for backend checks",
                "image": "product_categories/dairy.webp",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        saved = self.db.product_categories.find_one({"name_id": "zz_hardening_test"})
        self.assertIsNotNone(saved)
        self.assertEqual(saved["name"], "ZZ Hardening Test")
        self.assertEqual(saved["name_id"], "zz_hardening_test")
        self.assertEqual(saved["image"], "product_categories/dairy.webp")
        self.assertNotIn("slug", saved)
        self.assertTrue(saved["active"])

    def test_duplicate_category_name_id_is_rejected(self):
        self.client.post(
            "/categories/products/create/",
            {"name": "ZZ Hardening Test", "description": ""},
        )
        response = self.client.post(
            "/categories/products/create/",
            {"name": "ZZ  HARDENING   TEST", "description": ""},
        )
        self.assertContains(response, "A category with this name already exists.")
        self.assertContains(response, "toast-error")
        self.assertEqual(
            self.db.product_categories.count_documents({"name_id": "zz_hardening_test"}),
            1,
        )

    def test_create_product_stores_category_id_objectid(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        self.assertIsNotNone(dairy)
        response = self.client.post(
            "/products/create/",
            {
                "name": "ZZ Hardening Oil",
                "description": "Temporary product",
                "category_id": str(dairy["_id"]),
                "aliases": "test oil",
                "measurement_types": ["volume", "culinary_volume"],
                "allowed_units": ["ml", "tbsp"],
                "default_unit": "ml",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        saved = self.db.products.find_one({"name_id": "zz_hardening_oil"})
        self.assertIsNotNone(saved)
        self.assertIsInstance(saved["category_id"], ObjectId)
        self.assertEqual(saved["category_id"], dairy["_id"])
        self.assertEqual(saved["name_id"], "zz_hardening_oil")
        self.assertNotIn("category", saved)
        self.assertNotIn("name_key", saved)
        self.assertEqual(saved["default_unit"], "ml")

    def test_default_unit_must_be_allowed(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        response = self.client.post(
            "/products/create/",
            {
                "name": "ZZ Hardening Oil",
                "description": "",
                "category_id": str(dairy["_id"]),
                "measurement_types": ["volume"],
                "allowed_units": ["ml"],
                "default_unit": "kg",
            },
        )
        self.assertContains(response, "Default unit must be one of the allowed units")
        self.assertIsNone(self.db.products.find_one({"name_id": "zz_hardening_oil"}))

    def test_duplicate_product_name_id_is_rejected(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        first = self.client.post(
            "/products/create/",
            {
                "name": "ZZ Hardening Oil",
                "description": "",
                "category_id": str(dairy["_id"]),
                "measurement_types": ["volume"],
                "allowed_units": ["ml"],
                "default_unit": "ml",
            },
            follow=True,
        )
        self.assertEqual(first.status_code, 200)
        response = self.client.post(
            "/products/create/",
            {
                "name": "zz hardening oil",
                "description": "",
                "category_id": str(dairy["_id"]),
                "measurement_types": ["volume"],
                "allowed_units": ["ml"],
                "default_unit": "ml",
            },
        )
        self.assertContains(response, "A product with this name already exists.")
        self.assertContains(response, "toast-error")
        self.assertEqual(generate_name_id("zz hardening oil"), "zz_hardening_oil")
        self.assertEqual(self.db.products.count_documents({"name_id": "zz_hardening_oil"}), 1)

    def test_export_uses_name_id_not_objectid(self):
        import tempfile

        with tempfile.TemporaryDirectory() as temp_dir:
            call_command("export_data", output_dir=temp_dir)
            data_dir = Path(temp_dir)
            categories = json.loads(
                (data_dir / "product_categories.json").read_text(encoding="utf-8")
            )
            products = json.loads(
                (data_dir / "products.json").read_text(encoding="utf-8")
            )
            dairy = next(item for item in categories if item["name_id"] == "dairy")
            self.assertEqual(dairy["image"], "product_categories/dairy.webp")
            self.assertTrue(all("slug" not in item for item in categories))
            egg = next(item for item in products if item["name"] == "Egg")
            self.assertEqual(egg["name_id"], "egg")
            self.assertEqual(egg["category_name_id"], "eggs")
            self.assertNotIn("category_id", egg)
            self.assertNotIn("category_slug", egg)
            self.assertNotIn("_id", egg)

    def test_edit_category_regenerates_name_id(self):
        self.client.post(
            "/categories/products/create/",
            {
                "name": "ZZ Hardening Test",
                "description": "old",
                "image": "",
            },
        )
        response = self.client.post(
            "/categories/products/zz_hardening_test/edit/",
            {
                "name": "ZZ Hardening Renamed",
                "description": "new",
                "image": "product_categories/vegetables.webp",
                "active": "on",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.db.product_categories.find_one({"name_id": "zz_hardening_test"}))
        saved = self.db.product_categories.find_one({"name_id": "zz_hardening_renamed"})
        self.assertIsNotNone(saved)
        self.assertEqual(saved["name"], "ZZ Hardening Renamed")
        self.assertEqual(saved["description"], "new")
        self.assertEqual(saved["image"], "product_categories/vegetables.webp")
        self.assertTrue(saved["active"])

    def test_product_category_form_offers_image_selector(self):
        response = self.client.get("/categories/products/create/")
        self.assertContains(response, 'name="image"')
        self.assertContains(response, "category-image-preview")
        self.assertContains(response, "product_categories/dairy.webp")
        self.assertContains(response, "images/placeholders/product_category_default.webp")
        self.assertContains(response, "/media/product_categories/dairy.webp")

    def test_edit_category_rejects_duplicate_name_id(self):
        self.client.post(
            "/categories/products/create/",
            {"name": "ZZ Hardening Test", "description": ""},
        )
        response = self.client.post(
            "/categories/products/zz_hardening_test/edit/",
            {"name": "Dairy", "description": "", "active": "on"},
        )
        self.assertContains(response, "A category with this name already exists.")
        self.assertContains(response, "toast-error")
        self.assertIsNotNone(self.db.product_categories.find_one({"name_id": "zz_hardening_test"}))
        self.assertEqual(
            self.db.product_categories.count_documents({"name_id": "dairy"}),
            1,
        )

    def test_suspend_and_reactivate_category(self):
        self.client.post(
            "/categories/products/create/",
            {"name": "ZZ Hardening Test", "description": ""},
        )
        suspend = self.client.post(
            "/categories/products/zz_hardening_test/active/",
            {"active": "0"},
            follow=True,
        )
        self.assertEqual(suspend.status_code, 200)
        self.assertFalse(
            self.db.product_categories.find_one({"name_id": "zz_hardening_test"})["active"]
        )
        self.assertContains(suspend, "Reactivate")
        self.assertContains(suspend, "Category suspended successfully.")
        self.assertContains(suspend, "toast-warning")
        self.assertContains(suspend, "Inactive")
        reactivate = self.client.post(
            "/categories/products/zz_hardening_test/active/",
            {"active": "1"},
            follow=True,
        )
        self.assertTrue(
            self.db.product_categories.find_one({"name_id": "zz_hardening_test"})["active"]
        )
        self.assertContains(reactivate, "Suspend")
        self.assertContains(reactivate, "Category reactivated successfully.")

    def test_edit_unknown_category_is_404(self):
        response = self.client.get("/categories/products/does_not_exist/edit/")
        self.assertEqual(response.status_code, 404)

    def test_edit_product_updates_fields_and_name_id(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        eggs = self.db.product_categories.find_one({"name_id": "eggs"})
        self.client.post(
            "/products/create/",
            {
                "name": "ZZ Hardening Oil",
                "description": "Temporary product",
                "category_id": str(dairy["_id"]),
                "aliases": "test oil",
                "measurement_types": ["volume"],
                "allowed_units": ["ml"],
                "default_unit": "ml",
            },
        )
        response = self.client.post(
            "/products/zz_hardening_oil/edit/",
            {
                "name": "ZZ Hardening Oil Two",
                "description": "Updated product",
                "category_id": str(eggs["_id"]),
                "aliases": "oil two",
                "measurement_types": ["volume", "culinary_volume"],
                "allowed_units": ["ml", "tbsp"],
                "default_unit": "tbsp",
                "active": "on",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.db.products.find_one({"name_id": "zz_hardening_oil"}))
        saved = self.db.products.find_one({"name_id": "zz_hardening_oil_two"})
        self.assertIsNotNone(saved)
        self.assertEqual(saved["name"], "ZZ Hardening Oil Two")
        self.assertEqual(saved["description"], "Updated product")
        self.assertEqual(saved["category_id"], eggs["_id"])
        self.assertEqual(saved["aliases"], ["oil two"])
        self.assertEqual(saved["default_unit"], "tbsp")
        self.assertTrue(saved["active"])

    def test_edit_product_rejects_duplicate_name_id(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        self.client.post(
            "/products/create/",
            {
                "name": "ZZ Hardening Oil",
                "category_id": str(dairy["_id"]),
                "measurement_types": ["volume"],
                "allowed_units": ["ml"],
                "default_unit": "ml",
            },
        )
        response = self.client.post(
            "/products/zz_hardening_oil/edit/",
            {
                "name": "Egg",
                "category_id": str(dairy["_id"]),
                "measurement_types": ["volume"],
                "allowed_units": ["ml"],
                "default_unit": "ml",
                "active": "on",
            },
        )
        self.assertContains(response, "A product with this name already exists.")
        self.assertContains(response, "toast-error")
        self.assertIsNotNone(self.db.products.find_one({"name_id": "zz_hardening_oil"}))
        self.assertEqual(self.db.products.count_documents({"name_id": "egg"}), 1)

    def test_suspend_and_reactivate_product(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        self.client.post(
            "/products/create/",
            {
                "name": "ZZ Hardening Oil",
                "category_id": str(dairy["_id"]),
                "measurement_types": ["volume"],
                "allowed_units": ["ml"],
                "default_unit": "ml",
            },
        )
        suspend = self.client.post(
            "/products/zz_hardening_oil/active/",
            {"active": "0"},
            follow=True,
        )
        self.assertFalse(self.db.products.find_one({"name_id": "zz_hardening_oil"})["active"])
        self.assertContains(suspend, "Product suspended successfully.")
        reactivate = self.client.post(
            "/products/zz_hardening_oil/active/",
            {"active": "1"},
            follow=True,
        )
        self.assertTrue(self.db.products.find_one({"name_id": "zz_hardening_oil"})["active"])
        self.assertContains(reactivate, "Product reactivated successfully.")

    def test_category_list_uses_edit_and_suspend_actions(self):
        response = self.client.get("/categories/products/")
        self.assertContains(response, "/categories/products/dairy/edit/")
        self.assertContains(response, "Suspend")
        self.assertContains(response, 'name="q"')
        self.assertContains(response, "fa-magnifying-glass")
        self.assertContains(response, "list-search-submit")
        self.assertContains(response, ">Search<")
        self.assertNotContains(response, ">Apply<")
        self.assertNotContains(response, "Clear filters")
        self.assertContains(response, "Inactive")
        self.assertNotContains(response, "Delete")

    def test_product_category_cards_link_to_filtered_products(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        self.assertIsNotNone(dairy)
        product_count = self.db.products.count_documents({"category_id": dairy["_id"]})

        response = self.client.get("/categories/products/")
        self.assertContains(response, 'href="/products/?category=dairy"')
        self.assertContains(response, "category-card-main")
        if product_count == 1:
            self.assertContains(response, "1 product")
        else:
            self.assertContains(response, f"{product_count} products")
        self.assertContains(response, "/media/product_categories/dairy.webp")
        self.assertContains(response, "All categories")
        self.assertContains(response, "data-category-view-btn")

    def test_category_hub_links_both_kinds(self):
        response = self.client.get("/categories/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "/categories/products/")
        self.assertContains(response, "/categories/recipes/")

    def test_unknown_category_kind_is_404(self):
        response = self.client.get("/categories/tags/")
        self.assertEqual(response.status_code, 404)

    def test_recipe_and_product_categories_are_separate(self):
        self.client.post(
            "/categories/recipes/create/",
            {"name": "ZZ Hardening Recipe Cat", "description": "recipe side"},
        )
        recipe_saved = self.db.recipe_categories.find_one(
            {"name_id": "zz_hardening_recipe_cat"}
        )
        self.assertIsNotNone(recipe_saved)
        self.assertIsNone(
            self.db.product_categories.find_one({"name_id": "zz_hardening_recipe_cat"})
        )
        self.assertEqual(
            self.db.recipe_categories.count_documents({"name_id": "other"}),
            1,
        )
        self.assertEqual(
            self.db.product_categories.count_documents({"name_id": "other"}),
            1,
        )

    def test_edit_recipe_category_regenerates_name_id(self):
        self.client.post(
            "/categories/recipes/create/",
            {"name": "ZZ Hardening Recipe Cat", "description": "old"},
        )
        response = self.client.post(
            "/categories/recipes/zz_hardening_recipe_cat/edit/",
            {
                "name": "ZZ Hardening Recipe Renamed",
                "description": "new",
                "active": "on",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(
            self.db.recipe_categories.find_one({"name_id": "zz_hardening_recipe_cat"})
        )
        saved = self.db.recipe_categories.find_one(
            {"name_id": "zz_hardening_recipe_renamed"}
        )
        self.assertEqual(saved["name"], "ZZ Hardening Recipe Renamed")
        self.assertEqual(saved["description"], "new")

    def test_suspend_and_reactivate_recipe_category(self):
        self.client.post(
            "/categories/recipes/create/",
            {"name": "ZZ Hardening Recipe Cat", "description": ""},
        )
        self.client.post(
            "/categories/recipes/zz_hardening_recipe_cat/active/",
            {"active": "0"},
            follow=True,
        )
        self.assertFalse(
            self.db.recipe_categories.find_one(
                {"name_id": "zz_hardening_recipe_cat"}
            )["active"]
        )
        self.client.post(
            "/categories/recipes/zz_hardening_recipe_cat/active/",
            {"active": "1"},
            follow=True,
        )
        self.assertTrue(
            self.db.recipe_categories.find_one(
                {"name_id": "zz_hardening_recipe_cat"}
            )["active"]
        )

    def test_export_includes_recipe_categories(self):
        import tempfile

        with tempfile.TemporaryDirectory() as temp_dir:
            call_command("export_data", output_dir=temp_dir)
            recipe_categories = json.loads(
                (Path(temp_dir) / "recipe_categories.json").read_text(encoding="utf-8")
            )
            desserts = next(item for item in recipe_categories if item["name_id"] == "desserts")
            self.assertEqual(desserts["name"], "Desserts")
            self.assertNotIn("_id", desserts)
            self.assertNotIn("slug", desserts)

    def test_category_status_filter_hides_inactive_from_active(self):
        self.client.post(
            "/categories/products/create/",
            {"name": "ZZ Hardening Test", "description": ""},
        )
        self.client.post(
            "/categories/products/zz_hardening_test/active/",
            {"active": "0", "status": "active"},
            follow=True,
        )
        active_list = self.client.get("/categories/products/?status=active")
        self.assertNotContains(active_list, "ZZ Hardening Test")
        inactive_list = self.client.get("/categories/products/?status=inactive")
        self.assertContains(inactive_list, "ZZ Hardening Test")
        self.assertContains(inactive_list, "Inactive")
        self.assertContains(inactive_list, "Reactivate")

    def test_product_status_filter_hides_inactive_from_active(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        self.client.post(
            "/products/create/",
            {
                "name": "ZZ Hardening Oil",
                "category_id": str(dairy["_id"]),
                "measurement_types": ["volume"],
                "allowed_units": ["ml"],
                "default_unit": "ml",
            },
        )
        self.client.post(
            "/products/zz_hardening_oil/active/",
            {"active": "0", "status": "active"},
        )
        active_list = self.client.get("/products/?status=active")
        self.assertNotContains(active_list, "ZZ Hardening Oil")
        inactive_list = self.client.get("/products/?status=inactive")
        self.assertContains(inactive_list, "ZZ Hardening Oil")
        self.assertContains(inactive_list, "Inactive")

    def test_edit_category_same_name_updates_description(self):
        self.client.post(
            "/categories/products/create/",
            {"name": "ZZ Hardening Test", "description": "old"},
        )
        response = self.client.post(
            "/categories/products/zz_hardening_test/edit/",
            {
                "name": "ZZ Hardening Test",
                "description": "only description changed",
                "active": "on",
            },
            follow=True,
        )
        self.assertContains(response, "Category updated successfully.")
        self.assertContains(response, "toast-success")
        saved = self.db.product_categories.find_one({"name_id": "zz_hardening_test"})
        self.assertEqual(saved["description"], "only description changed")

    def test_duplicate_recipe_category_shows_error_toast(self):
        response = self.client.post(
            "/categories/recipes/create/",
            {"name": "DESSERTS", "description": ""},
        )
        self.assertContains(response, "A category with this name already exists.")
        self.assertContains(response, "toast-error")
        self.assertEqual(self.db.recipe_categories.count_documents({"name_id": "desserts"}), 1)

    def test_create_success_uses_toast(self):
        response = self.client.post(
            "/categories/products/create/",
            {"name": "ZZ Hardening Test", "description": ""},
            follow=True,
        )
        self.assertContains(response, "Category created successfully.")
        self.assertContains(response, "toast-success")

    def _recipe_payload(self, **overrides):
        water = self.db.products.find_one({"name_id": "water"})
        oil = self.db.products.find_one({"name_id": "olive_oil"})
        doughs = self.db.recipe_categories.find_one({"name_id": "doughs"})
        mains = self.db.recipe_categories.find_one({"name_id": "main_courses"})
        payload = {
            "name": "ZZ Hardening Pizza",
            "description": "Test recipe",
            "servings": "4",
            "difficulty": "medium",
            "prep_time_minutes": "30",
            "cook_time_minutes": "10",
            "tags": "Italian, Oven",
            "category_ids": [str(doughs["_id"]), str(mains["_id"])],
            "ingredient_product_id": [str(water["_id"]), str(oil["_id"])],
            "ingredient_quantity": ["1", "1"],
            "ingredient_unit": ["cup", "tbsp"],
            "ingredient_preparation": ["", ""],
            "step_description": ["Mix.", "Bake."],
        }
        payload.update(overrides)
        return payload

    def test_create_recipe_stores_used_unit_not_default(self):
        water = self.db.products.find_one({"name_id": "water"})
        oil = self.db.products.find_one({"name_id": "olive_oil"})
        response = self.client.post("/recipes/create/", self._recipe_payload(), follow=True)
        self.assertEqual(response.status_code, 200)
        saved = self.db.recipes.find_one({"name_id": "zz_hardening_pizza"})
        self.assertIsNotNone(saved)
        self.assertEqual(saved["servings"], 4)
        self.assertEqual(saved["tags"], ["italian", "oven"])
        self.assertEqual(len(saved["category_ids"]), 2)
        self.assertIsInstance(saved["category_ids"][0], ObjectId)
        self.assertEqual(saved["ingredients"][0]["product_id"], water["_id"])
        self.assertEqual(saved["ingredients"][0]["unit"], "cup")
        self.assertNotEqual(saved["ingredients"][0]["unit"], water["default_unit"])
        self.assertEqual(saved["ingredients"][1]["product_id"], oil["_id"])
        self.assertEqual(saved["ingredients"][1]["unit"], "tbsp")
        self.assertNotIn("default_unit", saved["ingredients"][0])
        self.assertNotIn("variant_id", saved["ingredients"][0])
        self.assertEqual(saved["steps"][0]["step_number"], 1)
        self.assertEqual(saved["steps"][1]["step_number"], 2)
        self.assertContains(response, "Recipe created successfully.")

    def test_recipe_ingredient_can_name_a_variant_or_stay_generic(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        grains = self.db.product_categories.find_one({"name_id": "grains_cereals"})
        self.client.post(
            "/products/create/",
            {
                "name": "ZZ Variant Milk",
                "category_id": str(dairy["_id"]),
                "measurement_types": ["volume"],
                "allowed_units": ["ml"],
                "default_unit": "ml",
            },
        )
        self.client.post(
            "/products/create/",
            {
                "name": "ZZ Variant Rice",
                "category_id": str(grains["_id"]),
                "measurement_types": ["mass"],
                "allowed_units": ["g"],
                "default_unit": "g",
            },
        )
        self.client.post("/products/zz_variant_milk/variants/", {"name": "Skimmed Milk"})
        self.client.post("/products/zz_variant_rice/variants/", {"name": "Basmati Rice"})
        milk = self.db.products.find_one({"name_id": "zz_variant_milk"})
        rice = self.db.products.find_one({"name_id": "zz_variant_rice"})
        skimmed = self.db.product_variants.find_one(
            {"product_id": milk["_id"], "name_id": "skimmed_milk"}
        )
        basmati = self.db.product_variants.find_one(
            {"product_id": rice["_id"], "name_id": "basmati_rice"}
        )
        created = self.client.post(
            "/recipes/create/",
            self._recipe_payload(
                name="ZZ Variant Pancakes",
                ingredient_product_id=[str(milk["_id"]), str(milk["_id"])],
                ingredient_variant_id=["", str(skimmed["_id"])],
                ingredient_quantity=["250", "200"],
                ingredient_unit=["ml", "ml"],
                ingredient_preparation=["", ""],
            ),
            follow=True,
        )
        self.assertContains(created, "Recipe created successfully.")
        saved = self.db.recipes.find_one({"name_id": "zz_variant_pancakes"})
        self.assertNotIn("variant_id", saved["ingredients"][0])
        self.assertEqual(saved["ingredients"][0]["quantity"], 250)
        self.assertEqual(saved["ingredients"][1]["variant_id"], skimmed["_id"])
        self.assertIsInstance(saved["ingredients"][1]["variant_id"], ObjectId)
        detail = self.client.get("/recipes/zz_variant_pancakes/")
        # Detail UI omits the generic "Any compatible variant" label.
        self.assertNotContains(detail, "Any compatible variant")
        self.assertContains(detail, "ZZ Variant Milk")
        self.assertContains(detail, "Skimmed Milk")
        form = self.client.get("/recipes/zz_variant_pancakes/edit/")
        self.assertContains(form, "Any compatible variant")
        self.assertContains(form, str(skimmed["_id"]))

        rejected = self.client.post(
            "/recipes/create/",
            self._recipe_payload(
                name="ZZ Mixed Milk",
                ingredient_product_id=[str(milk["_id"])],
                ingredient_variant_id=[str(basmati["_id"])],
                ingredient_quantity=["250"],
                ingredient_unit=["ml"],
                ingredient_preparation=[""],
            ),
        )
        self.assertContains(rejected, "ZZ Variant Milk: choose a variant of this product.")
        self.assertIsNone(self.db.recipes.find_one({"name_id": "zz_mixed_milk"}))

    def test_recipe_rejects_unit_outside_allowed_units(self):
        water = self.db.products.find_one({"name_id": "water"})
        payload = self._recipe_payload(
            ingredient_product_id=[str(water["_id"])],
            ingredient_quantity=["1"],
            ingredient_unit=["unit"],
            ingredient_preparation=[""],
        )
        response = self.client.post("/recipes/create/", payload)
        self.assertContains(response, "is not allowed")
        self.assertIsNone(self.db.recipes.find_one({"name_id": "zz_hardening_pizza"}))

    def test_duplicate_recipe_name_id_is_rejected(self):
        self.client.post("/recipes/create/", self._recipe_payload())
        response = self.client.post(
            "/recipes/create/",
            self._recipe_payload(name="zz hardening pizza"),
        )
        self.assertContains(response, "A recipe with this name already exists.")
        self.assertEqual(self.db.recipes.count_documents({"name_id": "zz_hardening_pizza"}), 1)

    def test_recipe_form_includes_product_unit_catalog(self):
        water = self.db.products.find_one({"name_id": "water"})
        response = self.client.get("/recipes/create/")
        self.assertContains(response, "product-catalog")
        self.assertContains(response, "product-options")
        self.assertContains(response, str(water["_id"]))
        self.assertContains(response, "default_unit")
        self.assertContains(response, "allowed_units")
        self.assertContains(response, "js-product-search")
        self.assertContains(response, "Search a product")
    def test_recipe_detail_shows_ingredients_and_steps(self):
        self.client.post("/recipes/create/", self._recipe_payload(), follow=True)
        response = self.client.get("/recipes/zz_hardening_pizza/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ZZ Hardening Pizza")
        self.assertContains(response, "recipe-detail-hero")
        self.assertContains(response, "recipe-detail-image")
        self.assertContains(response, "placeholders/recipe_default.webp")
        self.assertContains(response, "Water")
        self.assertContains(response, "cup")
        self.assertContains(response, "Olive Oil")
        self.assertContains(response, "tbsp")
        self.assertContains(response, "Mix.")
        self.assertContains(response, "Bake.")
        self.assertContains(response, "Active")
        self.assertContains(response, "data-recipe-ingredients")
        self.assertContains(response, "data-servings-value")
        self.assertContains(response, "data-ingredient-check")
        self.assertContains(response, "recipe-step")
        self.assertContains(response, "Total time")
        self.assertContains(response, "40 min")  # prep 30 + cook 10 from payload
        self.assertContains(response, "/recipes/zz_hardening_pizza/edit/")

    def test_recipe_form_allows_image_management_for_logged_in_users(self):
        create_form = self.client.get("/recipes/create/")
        self.assertContains(create_form, "entity-image-field")
        self.assertContains(create_form, 'enctype="multipart/form-data"')
        self.assertContains(create_form, "placeholders/recipe_default.webp")

        payload = self._recipe_payload()
        payload["image_url"] = "https://example.com/pizza.jpg"
        created = self.client.post("/recipes/create/", payload, follow=True)
        self.assertEqual(created.status_code, 200)
        saved = self.db.recipes.find_one({"name_id": "zz_hardening_pizza"})
        self.assertEqual(
            saved.get("image"),
            {
                "source": "url",
                "path": None,
                "url": "https://example.com/pizza.jpg",
            },
        )
        detail = self.client.get("/recipes/zz_hardening_pizza/")
        self.assertContains(detail, "https://example.com/pizza.jpg")
        self.assertNotContains(detail, "placeholders/recipe_default.webp")

        # Regular users can also manage recipe images (unlike products).
        self.client.post("/logout/")
        self.db.users.insert_one(
            build_user_document(
                username="zz_recipe_image_user",
                email="zz_recipe_image_user@example.com",
                password_hash=make_password(self._password),
                role="user",
            )
        )
        login = self.client.post(
            "/login/",
            {"identifier": "zz_recipe_image_user", "password": self._password},
        )
        self.assertEqual(login.status_code, 302)
        cleared = self.client.post(
            "/recipes/zz_hardening_pizza/edit/",
            {
                **self._recipe_payload(),
                "image_clear": "on",
            },
            follow=True,
        )
        self.assertEqual(cleared.status_code, 200)
        updated = self.db.recipes.find_one({"name_id": "zz_hardening_pizza"})
        self.assertEqual(
            updated.get("image"),
            {"source": None, "path": None, "url": None},
        )
        detail_after = self.client.get("/recipes/zz_hardening_pizza/")
        self.assertContains(detail_after, "placeholders/recipe_default.webp")

    def test_edit_recipe_updates_fields_and_reorders_steps(self):
        self.client.post("/recipes/create/", self._recipe_payload())
        water = self.db.products.find_one({"name_id": "water"})
        oil = self.db.products.find_one({"name_id": "olive_oil"})
        doughs = self.db.recipe_categories.find_one({"name_id": "doughs"})
        form = self.client.get("/recipes/zz_hardening_pizza/edit/")
        self.assertContains(form, 'value="ZZ Hardening Pizza"')
        self.assertContains(form, 'data-selected="cup"')
        self.assertContains(form, "Bake.")

        response = self.client.post(
            "/recipes/zz_hardening_pizza/edit/",
            self._recipe_payload(
                name="ZZ Hardening Pizza Edited",
                servings="6",
                ingredient_product_id=[str(oil["_id"]), str(water["_id"])],
                ingredient_quantity=["2", "1"],
                ingredient_unit=["tsp", "cup"],
                ingredient_preparation=["", ""],
                step_description=["Bake.", "Mix."],
                category_ids=[str(doughs["_id"])],
            ),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Recipe updated successfully.")
        self.assertContains(response, "ZZ Hardening Pizza Edited")
        saved = self.db.recipes.find_one({"name_id": "zz_hardening_pizza_edited"})
        self.assertIsNotNone(saved)
        self.assertIsNone(self.db.recipes.find_one({"name_id": "zz_hardening_pizza"}))
        self.assertEqual(saved["servings"], 6)
        self.assertEqual(len(saved["category_ids"]), 1)
        self.assertEqual(saved["ingredients"][0]["product_id"], oil["_id"])
        self.assertEqual(saved["ingredients"][0]["unit"], "tsp")
        self.assertEqual(saved["ingredients"][0]["quantity"], 2)
        self.assertNotIn("default_unit", saved["ingredients"][0])
        self.assertEqual(saved["steps"][0]["description"], "Bake.")
        self.assertEqual(saved["steps"][0]["step_number"], 1)
        self.assertEqual(saved["steps"][1]["description"], "Mix.")
        self.assertEqual(saved["steps"][1]["step_number"], 2)

    def test_edit_recipe_rejects_unit_outside_allowed_units(self):
        self.client.post("/recipes/create/", self._recipe_payload())
        water = self.db.products.find_one({"name_id": "water"})
        payload = self._recipe_payload(
            ingredient_product_id=[str(water["_id"])],
            ingredient_quantity=["1"],
            ingredient_unit=["unit"],
            ingredient_preparation=[""],
        )
        response = self.client.post("/recipes/zz_hardening_pizza/edit/", payload)
        self.assertContains(response, "is not allowed")
        saved = self.db.recipes.find_one({"name_id": "zz_hardening_pizza"})
        self.assertEqual(saved["ingredients"][0]["unit"], "cup")

    def test_suspend_and_reactivate_recipe(self):
        self.client.post("/recipes/create/", self._recipe_payload())
        suspend = self.client.post(
            "/recipes/zz_hardening_pizza/active/",
            {"active": "0", "status": "all"},
            follow=True,
        )
        self.assertEqual(suspend.status_code, 200)
        self.assertFalse(self.db.recipes.find_one({"name_id": "zz_hardening_pizza"})["active"])
        self.assertContains(suspend, "Reactivate")
        self.assertContains(suspend, "Recipe suspended successfully.")
        self.assertContains(suspend, "Inactive")
        reactivate = self.client.post(
            "/recipes/zz_hardening_pizza/active/",
            {"active": "1", "status": "all"},
            follow=True,
        )
        self.assertTrue(self.db.recipes.find_one({"name_id": "zz_hardening_pizza"})["active"])
        self.assertContains(reactivate, "Suspend")
        self.assertContains(reactivate, "Recipe reactivated successfully.")

    def test_recipe_list_uses_view_edit_and_suspend_actions(self):
        created = self.client.post("/recipes/create/", self._recipe_payload(), follow=True)
        self.assertEqual(created.status_code, 200)
        response = self.client.get("/recipes/?q=ZZ+Hardening+Pizza")
        self.assertContains(response, "recipe-grid-card")
        self.assertContains(response, "recipes-grid")
        self.assertContains(response, "data-recipe-view-btn")
        self.assertContains(response, "placeholders/recipe_default.webp")
        self.assertContains(response, "/recipes/zz_hardening_pizza/")
        self.assertContains(response, "/recipes/zz_hardening_pizza/edit/")
        self.assertContains(response, "View")
        self.assertContains(response, "Edit")
        self.assertContains(response, "Suspend")
        self.assertContains(response, 'name="q"')
        self.assertContains(response, "recipe-grid-actions")
        self.assertNotContains(response, "Delete")

    def test_recipe_status_filter_hides_inactive_from_active(self):
        self.client.post("/recipes/create/", self._recipe_payload())
        self.db.recipes.update_one(
            {"name_id": "zz_hardening_pizza"},
            {"$set": {"active": False}},
        )
        active = self.client.get("/recipes/?status=active")
        self.assertNotContains(active, "ZZ Hardening Pizza")
        inactive = self.client.get("/recipes/?status=inactive")
        self.assertContains(inactive, "ZZ Hardening Pizza")

    def test_category_search_is_case_insensitive(self):
        response = self.client.get("/categories/products/?q=DaIrY")
        self.assertContains(response, "Dairy")
        self.assertContains(response, "Clear filters")
        by_description = self.client.get("/categories/products/?q=yogurt")
        self.assertContains(by_description, "Dairy")
        missing = self.client.get("/categories/products/?q=zzzz_not_found")
        self.assertContains(missing, "No categories match these filters.")

    def test_product_search_matches_name_and_aliases(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        self.client.post(
            "/products/create/",
            {
                "name": "ZZ Mozzarella Cheese",
                "category_id": str(dairy["_id"]),
                "aliases": "Muzzarella, Mozzarella",
                "measurement_types": ["mass"],
                "allowed_units": ["g", "kg"],
                "default_unit": "g",
            },
        )
        by_alias = self.client.get("/products/?q=muzzarella")
        self.assertContains(by_alias, "ZZ Mozzarella Cheese")
        by_case = self.client.get("/products/?q=APPLE")
        self.assertContains(by_case, "Apple")
        self.assertContains(by_case, "Apple Cider Vinegar")

    def test_product_filters_combine_search_category_unit_and_status(self):
        oils = self.db.product_categories.find_one({"name_id": "oils_fats"})
        self.assertIsNotNone(oils)
        self.assertIsNotNone(self.db.products.find_one({"name_id": "olive_oil"}))

        response = self.client.get(
            "/products/",
            {
                "q": "oil",
                "category": "oils_fats",
                "unit": "tbsp",
                "status": "active",
            },
        )
        self.assertContains(response, "Olive Oil")
        self.assertContains(response, "Clear filters")

        wrong_unit = self.client.get(
            "/products/",
            {
                "q": "oil",
                "category": "oils_fats",
                "unit": "dozen",
                "status": "active",
            },
        )
        self.assertNotContains(wrong_unit, "Olive Oil")
    def test_recipe_filters_combine_name_category_ingredient_difficulty_and_tags(self):
        self.client.post("/recipes/create/", self._recipe_payload())
        oil = self.db.products.find_one({"name_id": "olive_oil"})
        response = self.client.get(
            "/recipes/",
            {
                "q": "pizza",
                "category": "doughs",
                "ingredients": oil["name_id"],
                "ingredient_match": "all",
                "difficulty": "medium",
                "tag": "oven",
                "max_prep": "60",
                "max_cook": "30",
                "status": "active",
            },
        )
        self.assertContains(response, "ZZ Hardening Pizza")
        self.assertContains(response, "Clear filters")
        self.assertContains(response, 'name="tag"')
        self.assertContains(response, 'name="max_prep"')
        self.assertContains(response, 'name="max_cook"')

        wrong = self.client.get(
            "/recipes/",
            {
                "q": "pizza",
                "category": "doughs",
                "ingredients": oil["name_id"],
                "ingredient_match": "all",
                "difficulty": "hard",
                "tag": "oven",
                "status": "active",
            },
        )
        self.assertNotContains(wrong, "ZZ Hardening Pizza")
        self.assertContains(wrong, "No recipes match these filters.")

        too_short_prep = self.client.get(
            "/recipes/",
            {
                "q": "pizza",
                "max_prep": "15",
                "status": "active",
            },
        )
        self.assertNotContains(too_short_prep, "ZZ Hardening Pizza")

    def test_recipe_multi_ingredient_filter_all_and_any(self):
        self.client.post("/recipes/create/", self._recipe_payload())
        water = self.db.products.find_one({"name_id": "water"})
        oil = self.db.products.find_one({"name_id": "olive_oil"})
        egg = self.db.products.find_one({"name_id": "egg"})
        self.assertIsNotNone(egg)

        all_match = self.client.get(
            "/recipes/",
            {
                "q": "ZZ Hardening",
                "ingredients": [water["name_id"], oil["name_id"]],
                "ingredient_match": "all",
                "status": "active",
            },
        )
        self.assertContains(all_match, "ZZ Hardening Pizza")
        self.assertContains(all_match, 'value="water"')
        self.assertContains(all_match, 'value="olive_oil"')

        all_missing = self.client.get(
            "/recipes/",
            {
                "q": "ZZ Hardening",
                "ingredients": [water["name_id"], egg["name_id"]],
                "ingredient_match": "all",
                "status": "active",
            },
        )
        self.assertNotContains(all_missing, "ZZ Hardening Pizza")

        any_match = self.client.get(
            "/recipes/",
            {
                "q": "ZZ Hardening",
                "ingredients": [egg["name_id"], oil["name_id"]],
                "ingredient_match": "any",
                "status": "active",
            },
        )
        self.assertContains(any_match, "ZZ Hardening Pizza")

        # Legacy single ingredient= param still works.
        legacy = self.client.get(
            "/recipes/",
            {"q": "ZZ Hardening", "ingredient": oil["name_id"], "status": "active"},
        )
        self.assertContains(legacy, "ZZ Hardening Pizza")

    def test_import_data_rebuilds_relations_on_separate_database(self):
        import tempfile

        from config.mongo import get_client

        db_name = "recipe_hub_test_import"
        client = get_client()
        with tempfile.TemporaryDirectory() as temp_dir:
            call_command("export_data", output_dir=temp_dir)
            expected = {
                name: len(json.loads((Path(temp_dir) / f"{name}.json").read_text(encoding="utf-8")))
                for name in (
                    "product_categories",
                    "recipe_categories",
                    "products",
                    "recipes",
                )
            }
            recipes_data = json.loads(
                (Path(temp_dir) / "recipes.json").read_text(encoding="utf-8")
            )
            self.assertGreaterEqual(expected["recipes"], 1)

            call_command(
                "import_data",
                database=db_name,
                input_dir=temp_dir,
                clear=True,
            )
            db = client[db_name]
            try:
                self.assertEqual(
                    db.product_categories.count_documents({}),
                    expected["product_categories"],
                )
                self.assertEqual(
                    db.recipe_categories.count_documents({}),
                    expected["recipe_categories"],
                )
                self.assertEqual(db.products.count_documents({}), expected["products"])
                self.assertEqual(db.recipes.count_documents({}), expected["recipes"])

                sample = next(item for item in recipes_data if item.get("ingredients"))
                recipe = db.recipes.find_one({"name_id": sample["name_id"]})
                self.assertIsNotNone(recipe)
                first = sample["ingredients"][0]
                product = db.products.find_one({"name_id": first["product_name_id"]})
                self.assertIsNotNone(product)
                self.assertEqual(recipe["ingredients"][0]["product_id"], product["_id"])
                self.assertEqual(recipe["ingredients"][0]["unit"], first["unit"])
                self.assertNotIn("product_name_id", recipe["ingredients"][0])

                if sample.get("category_name_ids"):
                    category = db.recipe_categories.find_one(
                        {"name_id": sample["category_name_ids"][0]}
                    )
                    self.assertIsNotNone(category)
                    self.assertIn(category["_id"], recipe["category_ids"])
            finally:
                client.drop_database(db_name)

    def test_product_list_paginates_in_mongo_and_keeps_filters(self):
        category_id = self.db.product_categories.insert_one(
            {
                "name": "ZZ Page Category",
                "name_id": "zz_page_category",
                "description": "",
                "active": True,
            }
        ).inserted_id
        for index in range(1, 26):
            self.db.products.insert_one(
                {
                    "name": f"ZZ Page Product {index:02d}",
                    "name_id": f"zz_page_product_{index:02d}",
                    "description": "",
                    "aliases": [f"page alias {index:02d}"],
                    "category_id": category_id,
                    "measurement_types": ["mass"],
                    "allowed_units": ["g", "kg"],
                    "default_unit": "g",
                    "active": True,
                }
            )

        page1 = self.client.get("/products/", {"q": "ZZ Page Product", "status": "active"})
        self.assertEqual(page1.status_code, 200)
        self.assertContains(page1, "ZZ Page Product 01")
        self.assertContains(page1, "ZZ Page Product 10")
        self.assertNotContains(page1, "ZZ Page Product 11")
        self.assertContains(page1, "Page 1 of 3")
        self.assertContains(page1, "25 results")
        self.assertContains(page1, "Siguiente")
        self.assertContains(page1, "fa-angle-right")
        self.assertContains(page1, "fa-angles-right")
        self.assertNotContains(page1, "Anterior")
        self.assertNotContains(page1, "fa-angle-left")
        self.assertNotContains(page1, "fa-angles-left")
        next_href = "/products/?q=ZZ+Page+Product&amp;status=active&amp;page=2"
        self.assertContains(page1, f'href="{next_href}"')

        page2 = self.client.get(
            "/products/",
            {"q": "ZZ Page Product", "status": "active", "page": "2"},
        )
        self.assertContains(page2, "ZZ Page Product 11")
        self.assertContains(page2, "ZZ Page Product 20")
        self.assertNotContains(page2, "ZZ Page Product 01")
        self.assertNotContains(page2, "ZZ Page Product 21")
        self.assertContains(page2, "Page 2 of 3")
        self.assertContains(page2, "Anterior")
        self.assertContains(page2, "fa-angles-left")
        self.assertContains(page2, "Siguiente")
        self.assertContains(page2, "fa-angles-right")
        self.assertContains(
            page2,
            'href="/products/?q=ZZ+Page+Product&amp;status=active&amp;page=3"',
        )
        self.assertContains(
            page2,
            'href="/products/?q=ZZ+Page+Product&amp;status=active"',
        )

        page3 = self.client.get(
            "/products/",
            {"q": "ZZ Page Product", "status": "active", "page": "3"},
        )
        self.assertContains(page3, "ZZ Page Product 21")
        self.assertContains(page3, "ZZ Page Product 25")
        self.assertNotContains(page3, "ZZ Page Product 20")
        self.assertContains(page3, "Page 3 of 3")
        self.assertContains(page3, "Anterior")
        self.assertContains(page3, "fa-angles-left")
        self.assertNotContains(page3, "Siguiente")
        self.assertNotContains(page3, "fa-angle-right")
        self.assertNotContains(page3, "fa-angles-right")

    def test_category_list_paginates_and_keeps_filters(self):
        for index in range(1, 26):
            self.db.product_categories.insert_one(
                {
                    "name": f"ZZ Page Cat {index:02d}",
                    "name_id": f"zz_page_cat_{index:02d}",
                    "description": f"category page {index:02d}",
                    "active": True,
                }
            )

        page1 = self.client.get(
            "/categories/products/",
            {"q": "ZZ Page Cat", "status": "active"},
        )
        self.assertEqual(page1.status_code, 200)
        self.assertContains(page1, "ZZ Page Cat 01")
        self.assertContains(page1, "ZZ Page Cat 10")
        self.assertNotContains(page1, "ZZ Page Cat 11")
        self.assertContains(page1, "Page 1 of 3")
        self.assertContains(
            page1,
            'href="/categories/products/?q=ZZ+Page+Cat&amp;status=active&amp;page=2"',
        )

        page2 = self.client.get(
            "/categories/products/",
            {"q": "ZZ Page Cat", "status": "active", "page": "2"},
        )
        self.assertContains(page2, "ZZ Page Cat 11")
        self.assertContains(page2, "ZZ Page Cat 20")
        self.assertNotContains(page2, "ZZ Page Cat 01")
        self.assertContains(page2, "Page 2 of 3")

    def test_recipe_list_paginates_and_keeps_filters(self):
        category_id = self.db.recipe_categories.insert_one(
            {
                "name": "ZZ Page Recipe Cat",
                "name_id": "zz_page_recipe_cat",
                "description": "",
                "active": True,
            }
        ).inserted_id
        for index in range(1, 26):
            self.db.recipes.insert_one(
                {
                    "name": f"ZZ Page Recipe {index:02d}",
                    "name_id": f"zz_page_recipe_{index:02d}",
                    "description": "",
                    "servings": 2,
                    "difficulty": "easy",
                    "prep_time_minutes": 10,
                    "cook_time_minutes": 5,
                    "tags": ["paged"],
                    "category_ids": [category_id],
                    "ingredients": [],
                    "steps": [{"step_number": 1, "description": "Cook."}],
                    "active": True,
                }
            )

        page1 = self.client.get(
            "/recipes/",
            {
                "q": "ZZ Page Recipe",
                "category": "zz_page_recipe_cat",
                "status": "active",
            },
        )
        self.assertEqual(page1.status_code, 200)
        self.assertContains(page1, "ZZ Page Recipe 01")
        self.assertContains(page1, "ZZ Page Recipe 10")
        self.assertNotContains(page1, "ZZ Page Recipe 11")
        self.assertContains(page1, "Page 1 of 3")
        self.assertContains(
            page1,
            'href="/recipes/?q=ZZ+Page+Recipe&amp;status=active&amp;category=zz_page_recipe_cat&amp;page=2"',
        )

        page2 = self.client.get(
            "/recipes/",
            {
                "q": "ZZ Page Recipe",
                "category": "zz_page_recipe_cat",
                "status": "active",
                "page": "2",
            },
        )
        self.assertContains(page2, "ZZ Page Recipe 11")
        self.assertContains(page2, "ZZ Page Recipe 20")
        self.assertNotContains(page2, "ZZ Page Recipe 01")
        self.assertContains(page2, "Page 2 of 3")

    def test_recipe_filter_show_more_uses_bootstrap_modals(self):
        response = self.client.get("/recipes/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-bs-target="#ingredientsFilterModal"')
        self.assertContains(response, 'id="ingredientsFilterModal"')
        self.assertContains(response, 'data-bs-target="#recipeCategoriesFilterModal"')
        self.assertContains(response, 'id="tagsFilterModal"')
        self.assertContains(response, "Search ingredients…")
        self.assertContains(response, "Search recipe categories…")
        self.assertContains(response, "Search tags…")
        self.assertContains(response, "filter-modal-letter")
        self.assertContains(response, "filter-modal-apply")
        self.assertNotContains(response, "js-ingredient-filter-combobox")

    def test_product_filter_show_more_uses_bootstrap_modals(self):
        response = self.client.get("/products/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-bs-target="#productCategoriesFilterModal"')
        self.assertContains(response, 'id="unitsFilterModal"')
        self.assertContains(response, "Search product categories…")
        self.assertContains(response, "Search units…")
        self.assertContains(response, "filter-modal-apply")

    def test_base_layout_includes_theme_toggle(self):
        response = self.client.get("/products/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-bs-theme="light"')
        self.assertContains(response, 'id="themeToggle"')
        self.assertContains(response, "core/theme.js")
        self.assertContains(response, "localStorage.getItem(\"theme\")")
        self.assertContains(response, "vendor/fontawesome/css/all.min.css")


class PaginationHelperTests(TestCase):
    def test_pagination_window_and_page_urls(self):
        from core.pagination import list_url_with_page, pagination_window

        self.assertEqual(pagination_window(1, 5), [1, 2, 3, 4, 5])
        self.assertEqual(pagination_window(5, 10), list(range(1, 11)))
        self.assertEqual(
            pagination_window(5, 12),
            [1, None, 3, 4, 5, 6, 7, None, 12],
        )
        self.assertEqual(
            list_url_with_page(
                "/products/",
                {"q": "oil", "category": "oils_fats", "status": "active"},
                3,
            ),
            "/products/?q=oil&category=oils_fats&status=active&page=3",
        )
        self.assertEqual(
            list_url_with_page(
                "/products/",
                {"q": "oil", "status": "active"},
                1,
            ),
            "/products/?q=oil&status=active",
        )


class FilterModalHelperTests(TestCase):
    def test_group_options_alphabetically(self):
        from core.filters_ui import group_options_alphabetically

        groups = group_options_alphabetically(
            [
                {"id": "banana", "name": "Banana"},
                {"id": "apple", "name": "Apple"},
                {"id": "bacon", "name": "Bacon"},
                {"id": "avocado", "name": "Avocado"},
            ]
        )
        self.assertEqual([group["letter"] for group in groups], ["A", "B"])
        self.assertEqual(
            [item["id"] for item in groups[0]["options"]],
            ["apple", "avocado"],
        )
        self.assertEqual(
            [item["id"] for item in groups[1]["options"]],
            ["bacon", "banana"],
        )

    def test_build_filter_modal_nav(self):
        from core.filters_ui import build_filter_modal_nav

        nav = build_filter_modal_nav(
            "/recipes/",
            {
                "q": "pizza",
                "category": "doughs",
                "status": "active",
                "ingredient_match": "all",
                "ingredients": ["olive_oil", "flour"],
                "tag": ["oven", "italian"],
            },
            scalar_keys=["q", "category", "status", "ingredient_match"],
            list_keys=["ingredients", "tag"],
        )
        self.assertEqual(nav["basePath"], "/recipes/")
        self.assertEqual(nav["params"]["category"], "doughs")
        self.assertEqual(nav["params"]["ingredient_match"], "all")
        self.assertEqual(nav["ingredients"], ["olive_oil", "flour"])
        self.assertEqual(nav["tag"], ["oven", "italian"])
        self.assertNotIn("tag", nav["params"])
