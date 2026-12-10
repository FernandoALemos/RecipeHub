from unittest.mock import patch

from bson import ObjectId
from django.contrib.auth.hashers import make_password
from django.test import Client, TestCase

from config.mongo import get_db
from core.store import ensure_indexes
from shopping_lists.documents import progress_from_items
from users.documents import build_user_document


class ShoppingListDemoTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_guest_sees_sample_lists_and_login_modal(self):
        response = self.client.get("/shopping-lists/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sample lists")
        self.assertContains(response, "Weekly Groceries")
        self.assertContains(response, "Weekend Shopping")
        self.assertContains(response, "Sample Week Plan")
        self.assertContains(response, "Example")
        self.assertNotContains(response, "Generated from Fer Planning")
        self.assertContains(response, 'id="loginRequiredModal"')
        self.assertContains(response, "fa-lock")
        self.assertContains(response, "Sign in to continue")
        self.assertContains(response, "Create")
        self.assertContains(response, 'data-bs-target="#loginRequiredModal"')
        self.assertNotContains(response, 'href="/shopping-lists/create/"')
        self.assertContains(response, 'href="/login/?next=/shopping-lists/"')
        self.assertContains(response, ">Sign In<")
        self.assertContains(response, 'href="/register/"')
        self.assertContains(response, ">Create an Account<")
        self.assertNotContains(response, "Your Shopping Lists")
        self.assertContains(response, "Flour 0000")
        self.assertContains(response, "Reset example")
        self.assertContains(response, "shopping_lists/demo_checklist.js")

    def test_guest_cannot_open_or_save_the_create_form(self):
        for method in ("get", "post"):
            response = getattr(self.client, method)(
                "/shopping-lists/create/",
                {"name": "Sneaky list"},
            )
            self.assertEqual(response.status_code, 302)
            self.assertIn("/login/", response.url)
            self.assertIn("next=/shopping-lists/create/", response.url)

    def test_guest_cannot_post_the_public_list(self):
        response = self.client.post("/shopping-lists/")
        self.assertEqual(response.status_code, 405)

    def test_signed_in_user_gets_a_create_link_instead_of_the_modal(self):
        user = {"_id": "ada-id", "username": "ada", "active": True, "role": "user"}
        with (
            patch("shopping_lists.views.get_current_user", return_value=user),
            patch("users.context_processors.get_current_user", return_value=user),
            patch("shopping_lists.views.load_lists", return_value=[]),
        ):
            response = self.client.get("/shopping-lists/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your Shopping Lists")
        self.assertContains(response, "Organize your groceries and simplify your shopping.")
        self.assertContains(response, "Shop smarter, waste less.")
        self.assertContains(response, "Total lists")
        self.assertContains(response, "All lists")
        self.assertContains(response, 'href="/shopping-lists/create/"')
        self.assertContains(response, "Sample lists")
        self.assertNotContains(response, 'id="loginRequiredModal"')
        self.assertNotContains(response, "Sign In")

    def test_signed_in_user_with_lists_hides_the_sample(self):
        user = {"_id": "ada-id", "username": "ada", "active": True, "role": "user"}
        lists = [
            {
                "id": "1",
                "name": "Weekly Groceries",
                "source": "manual",
                "source_label": "Manual shopping list",
                "purchased": 5,
                "total": 12,
                "percent": 42,
                "progress_label": "In Progress",
                "progress_kind": "progress",
                "progress_text": "5 of 12 items purchased",
            }
        ]
        with (
            patch("shopping_lists.views.get_current_user", return_value=user),
            patch("users.context_processors.get_current_user", return_value=user),
            patch("shopping_lists.views.load_lists", return_value=lists),
        ):
            response = self.client.get("/shopping-lists/")
        self.assertContains(response, "Weekly Groceries")
        self.assertContains(response, "Manual shopping list")
        self.assertContains(response, "In Progress")
        self.assertContains(response, "5 of 12 items purchased")
        self.assertContains(response, "fa-eye")
        self.assertContains(response, 'data-bs-title="View"')
        self.assertContains(response, "Active lists")
        self.assertNotContains(response, "Sample lists")
        self.assertNotContains(response, "You don't have any shopping lists yet.")

    def test_home_and_nav_link_to_shopping_lists(self):
        response = self.client.get("/")
        self.assertContains(response, 'href="/shopping-lists/"')
        self.assertContains(response, "Shopping Lists")
        self.assertNotContains(response, "coming later")


class ShoppingListCreateTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()
        self._password = "ComplexPassphrase99"
        self.db.users.insert_one(
            build_user_document(
                username="zz_shop_owner",
                email="zz_shop_owner@example.com",
                password_hash=make_password(self._password),
                role="user",
            )
        )
        other = self.db.users.insert_one(
            build_user_document(
                username="zz_shop_other",
                email="zz_shop_other@example.com",
                password_hash=make_password(self._password),
                role="admin",
            )
        )
        self.other_id = other.inserted_id
        login = self.client.post(
            "/login/",
            {"identifier": "zz_shop_owner", "password": self._password},
        )
        self.assertEqual(login.status_code, 302)

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        owners = list(
            self.db.users.find(
                {"username": {"$regex": r"^zz_shop_"}},
                {"_id": 1},
            )
        )
        owner_ids = [owner["_id"] for owner in owners]
        if owner_ids:
            self.db.shopping_lists.delete_many({"user_id": {"$in": owner_ids}})
        self.db.shopping_lists.delete_many({"name": {"$regex": r"^ZZ "}})
        self.db.products.delete_many({"name_id": {"$regex": r"^zz_butter_shop"}})
        self.db.product_variants.delete_many({"name_id": {"$regex": r"^zz_butter_"}})
        self.db.users.delete_many({"username": {"$regex": r"^zz_shop_"}})

    def test_create_saves_only_the_signed_in_users_list(self):
        response = self.client.post(
            "/shopping-lists/create/",
            {"name": "ZZ Weekly Groceries", "source": "manual"},
        )
        owner = self.db.users.find_one({"username": "zz_shop_owner"})
        saved = self.db.shopping_lists.find_one({"name": "ZZ Weekly Groceries"})
        self.assertIsNotNone(saved)
        self.assertEqual(saved["user_id"], owner["_id"])
        self.assertNotEqual(saved["user_id"], self.other_id)
        self.assertEqual(saved["source"], "manual")
        self.assertIsNone(saved["meal_plan_id"])
        self.assertEqual(saved["items"], [])
        self.assertEqual(saved["status"], "active")
        self.assertRedirects(response, f"/shopping-lists/{saved['_id']}/")

        listed = self.client.get("/shopping-lists/")
        self.assertContains(listed, "ZZ Weekly Groceries")
        self.assertContains(listed, "Manual shopping list")
        self.assertContains(listed, "Not Started")
        self.assertContains(listed, "fa-eye")
        self.assertNotContains(listed, "Sample lists")
        self.assertNotContains(listed, 'id="loginRequiredModal"')

    def test_create_form_suggests_a_name(self):
        response = self.client.get("/shopping-lists/create/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="My Shopping List"')
        self.assertContains(response, "Create Shopping List")
        self.assertContains(response, "Generate from Meal Plan")
        self.assertContains(response, "Manual shopping list")

    def test_create_requires_a_name(self):
        response = self.client.post("/shopping-lists/create/", {"name": "   "})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Name is required.")
        self.assertEqual(
            self.db.shopping_lists.count_documents({"name": {"$regex": r"^ZZ "}}),
            0,
        )

    def test_owner_can_view_empty_checklist_and_others_cannot(self):
        created = self.client.post(
            "/shopping-lists/create/",
            {"name": "ZZ Private List", "source": "manual"},
        )
        shopping_list = self.db.shopping_lists.find_one({"name": "ZZ Private List"})
        list_id = str(shopping_list["_id"])
        self.assertRedirects(created, f"/shopping-lists/{list_id}/")

        detail = self.client.get(f"/shopping-lists/{list_id}/")
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "ZZ Private List")
        self.assertContains(detail, "Shopping checklist")
        self.assertContains(detail, "No products on this list yet.")

        other = Client()
        other_login = other.post(
            "/login/",
            {"identifier": "zz_shop_other", "password": self._password},
        )
        self.assertEqual(other_login.status_code, 302)
        self.assertEqual(other.get(f"/shopping-lists/{list_id}/").status_code, 404)
        other_list = other.get("/shopping-lists/")
        self.assertNotContains(other_list, "ZZ Private List")

    def test_owner_can_toggle_purchased_on_an_item(self):
        owner = self.db.users.find_one({"username": "zz_shop_owner"})
        item_id = ObjectId()
        inserted = self.db.shopping_lists.insert_one(
            {
                "user_id": owner["_id"],
                "name": "ZZ Toggle List",
                "source": "manual",
                "meal_plan_id": None,
                "status": "active",
                "items": [
                    {
                        "item_id": item_id,
                        "product_id": ObjectId(),
                        "variant_id": None,
                        "product_name": "Flour 0000",
                        "variant_name": "",
                        "quantity": 500,
                        "unit": "g",
                        "purchased": False,
                    }
                ],
            }
        )
        list_id = str(inserted.inserted_id)
        toggled = self.client.post(
            f"/shopping-lists/{list_id}/items/toggle/",
            {"item_id": str(item_id)},
        )
        self.assertRedirects(toggled, f"/shopping-lists/{list_id}/")
        saved = self.db.shopping_lists.find_one({"_id": inserted.inserted_id})
        self.assertTrue(saved["items"][0]["purchased"])
        detail = self.client.get(f"/shopping-lists/{list_id}/")
        self.assertContains(detail, "Flour 0000")
        self.assertContains(detail, "1/1")
        self.assertContains(detail, "is-purchased")
        self.assertContains(detail, "Add item")
        self.assertContains(detail, "Changes save immediately")

    def test_add_edit_and_remove_item_on_manual_list(self):
        created = self.client.post(
            "/shopping-lists/create/",
            {"name": "ZZ Editable List", "source": "manual"},
        )
        shopping_list = self.db.shopping_lists.find_one({"name": "ZZ Editable List"})
        list_id = str(shopping_list["_id"])
        self.assertRedirects(created, f"/shopping-lists/{list_id}/")

        product = self.db.products.insert_one(
            {
                "name": "ZZ Butter",
                "name_id": "zz_butter_shop_item",
                "allowed_units": ["g", "kg"],
                "default_unit": "g",
                "active": True,
            }
        )
        variant = self.db.product_variants.insert_one(
            {
                "product_id": product.inserted_id,
                "name": "Unsalted",
                "name_id": "zz_butter_unsalted",
                "active": True,
            }
        )

        add_page = self.client.get(f"/shopping-lists/{list_id}/items/add/")
        self.assertEqual(add_page.status_code, 200)
        self.assertContains(add_page, "Save item")
        self.assertContains(add_page, "ZZ Butter")
        self.assertContains(add_page, 'id="shop-product-catalog"')
        # json_script must receive a dict; double-encoding would break unit options.
        self.assertContains(add_page, '"allowed_units": ["g", "kg"]')
        self.assertContains(add_page, "shopping_lists/item_form.js")

        added = self.client.post(
            f"/shopping-lists/{list_id}/items/add/",
            {
                "product_id": str(product.inserted_id),
                "variant_id": str(variant.inserted_id),
                "quantity": "200",
                "unit": "g",
            },
        )
        self.assertRedirects(added, f"/shopping-lists/{list_id}/")
        saved = self.db.shopping_lists.find_one({"_id": shopping_list["_id"]})
        self.assertEqual(len(saved["items"]), 1)
        item = saved["items"][0]
        self.assertEqual(item["product_name"], "ZZ Butter")
        self.assertEqual(item["variant_name"], "Unsalted")
        self.assertEqual(item["quantity"], 200)
        self.assertEqual(item["unit"], "g")
        self.assertFalse(item["purchased"])

        item_id = str(item["item_id"])
        edited = self.client.post(
            f"/shopping-lists/{list_id}/items/{item_id}/edit/",
            {
                "product_id": str(product.inserted_id),
                "variant_id": str(variant.inserted_id),
                "quantity": "0.25",
                "unit": "kg",
            },
        )
        self.assertRedirects(edited, f"/shopping-lists/{list_id}/")
        saved = self.db.shopping_lists.find_one({"_id": shopping_list["_id"]})
        self.assertEqual(saved["items"][0]["quantity"], 0.25)
        self.assertEqual(saved["items"][0]["unit"], "kg")

        detail = self.client.get(f"/shopping-lists/{list_id}/")
        self.assertContains(detail, "ZZ Butter — Unsalted")
        self.assertContains(detail, "0.25 kg")

        removed = self.client.post(
            f"/shopping-lists/{list_id}/items/remove/",
            {"item_id": item_id},
        )
        self.assertRedirects(removed, f"/shopping-lists/{list_id}/")
        saved = self.db.shopping_lists.find_one({"_id": shopping_list["_id"]})
        self.assertEqual(saved["items"], [])


class ShoppingListDocumentTests(TestCase):
    def test_progress_labels(self):
        idle = progress_from_items([])
        self.assertEqual(idle["progress_label"], "Not Started")
        self.assertEqual(idle["percent"], 0)

        started = progress_from_items(
            [{"purchased": True}, {"purchased": False}, {"purchased": False}]
        )
        self.assertEqual(started["progress_label"], "In Progress")
        self.assertEqual(started["percent"], 33)

        done = progress_from_items([{"purchased": True}, {"purchased": True}])
        self.assertEqual(done["progress_label"], "Completed")
        self.assertEqual(done["percent"], 100)


class ShoppingListGenerateTests(TestCase):
    def setUp(self):
        from datetime import date

        from meal_plans.documents import as_utc_midnight, build_meal_plan_document

        self.client = Client()
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()
        self._password = "ComplexPassphrase99"
        self.db.users.insert_one(
            build_user_document(
                username="zz_shop_gen",
                email="zz_shop_gen@example.com",
                password_hash=make_password(self._password),
                role="user",
            )
        )
        owner = self.db.users.find_one({"username": "zz_shop_gen"})
        self.owner = owner
        login = self.client.post(
            "/login/",
            {"identifier": "zz_shop_gen", "password": self._password},
        )
        self.assertEqual(login.status_code, 302)

        flour = self.db.products.insert_one(
            {
                "name": "ZZ Flour",
                "name_id": "zz_flour_shop",
                "allowed_units": ["g", "kg"],
                "default_unit": "g",
                "active": True,
            }
        )
        milk = self.db.products.insert_one(
            {
                "name": "ZZ Milk",
                "name_id": "zz_milk_shop",
                "allowed_units": ["ml", "l"],
                "default_unit": "ml",
                "active": True,
            }
        )
        self.flour_id = flour.inserted_id
        self.milk_id = milk.inserted_id
        variant = self.db.product_variants.insert_one(
            {
                "product_id": self.flour_id,
                "name": "0000",
                "name_id": "zz_flour_0000",
                "active": True,
            }
        )
        self.variant_id = variant.inserted_id

        monday_recipe = self.db.recipes.insert_one(
            {
                "name": "ZZ Monday Pancakes",
                "name_id": "zz_monday_pancakes",
                "servings": 2,
                "active": True,
                "ingredients": [
                    {
                        "product_id": self.flour_id,
                        "variant_id": self.variant_id,
                        "quantity": 200,
                        "unit": "g",
                    },
                    {
                        "product_id": self.milk_id,
                        "quantity": 250,
                        "unit": "ml",
                    },
                ],
            }
        )
        friday_recipe = self.db.recipes.insert_one(
            {
                "name": "ZZ Friday Toast",
                "name_id": "zz_friday_toast",
                "servings": 1,
                "active": True,
                "ingredients": [
                    {
                        "product_id": self.flour_id,
                        "variant_id": self.variant_id,
                        "quantity": 100,
                        "unit": "g",
                    },
                    {
                        "product_id": self.milk_id,
                        "quantity": 0.5,
                        "unit": "l",
                    },
                ],
            }
        )

        plan = build_meal_plan_document(
            user_id=owner["_id"],
            name="ZZ Fer Planning",
            start=date(2026, 10, 26),
        )
        plan["days"] = [
            {
                "date": as_utc_midnight(date(2026, 10, 26)),
                "meals": [
                    {
                        "recipe_id": monday_recipe.inserted_id,
                        "meal_type": "breakfast",
                        "servings": 2,
                    }
                ],
            },
            {
                "date": as_utc_midnight(date(2026, 10, 30)),
                "meals": [
                    {
                        "recipe_id": friday_recipe.inserted_id,
                        "meal_type": "dinner",
                        "servings": 1,
                    }
                ],
            },
        ]
        inserted = self.db.meal_plans.insert_one(plan)
        self.plan_id = inserted.inserted_id

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        owners = list(
            self.db.users.find(
                {"username": {"$regex": r"^zz_shop_gen"}},
                {"_id": 1},
            )
        )
        owner_ids = [owner["_id"] for owner in owners]
        if owner_ids:
            self.db.shopping_lists.delete_many({"user_id": {"$in": owner_ids}})
            self.db.meal_plans.delete_many({"user_id": {"$in": owner_ids}})
        self.db.shopping_lists.delete_many({"name": {"$regex": r"^ZZ "}})
        self.db.meal_plans.delete_many({"name": {"$regex": r"^ZZ "}})
        self.db.recipes.delete_many({"name_id": {"$regex": r"^zz_"}})
        self.db.product_variants.delete_many({"name_id": {"$regex": r"^zz_"}})
        self.db.products.delete_many({"name_id": {"$regex": r"^zz_"}})
        self.db.users.delete_many({"username": {"$regex": r"^zz_shop_gen"}})

    def test_generate_from_meal_plan_includes_every_day(self):
        response = self.client.post(
            "/shopping-lists/create/",
            {
                "name": "ZZ Plan Groceries",
                "source": "meal_plan",
                "meal_plan_id": str(self.plan_id),
            },
        )
        saved = self.db.shopping_lists.find_one({"name": "ZZ Plan Groceries"})
        self.assertIsNotNone(saved)
        self.assertRedirects(response, f"/shopping-lists/{saved['_id']}/")
        self.assertEqual(saved["source"], "meal_plan")
        self.assertEqual(saved["meal_plan_id"], self.plan_id)
        self.assertEqual(saved["meal_plan_name"], "ZZ Fer Planning")

        by_product = {item["product_id"]: item for item in saved["items"]}
        # Monday 200g + Friday 100g = 300g of the same flour variant.
        self.assertEqual(by_product[self.flour_id]["quantity"], 300)
        self.assertEqual(by_product[self.flour_id]["unit"], "g")
        # Monday 250ml + Friday 0.5l = 750ml.
        self.assertEqual(by_product[self.milk_id]["quantity"], 750)
        self.assertEqual(by_product[self.milk_id]["unit"], "ml")

        detail = self.client.get(f"/shopping-lists/{saved['_id']}/")
        self.assertContains(detail, "ZZ Flour — 0000")
        self.assertContains(detail, "ZZ Milk")
        self.assertContains(detail, "Refresh from meal plan")
        self.assertContains(detail, "Generated from ZZ Fer Planning")

    def test_refresh_picks_up_meals_added_later(self):
        from datetime import date

        created = self.client.post(
            "/shopping-lists/create/",
            {
                "name": "ZZ Refresh Groceries",
                "source": "meal_plan",
                "meal_plan_id": str(self.plan_id),
            },
        )
        saved = self.db.shopping_lists.find_one({"name": "ZZ Refresh Groceries"})
        self.assertRedirects(created, f"/shopping-lists/{saved['_id']}/")
        self.assertEqual(len(saved["items"]), 2)

        egg = self.db.products.insert_one(
            {
                "name": "ZZ Egg",
                "name_id": "zz_egg_shop",
                "allowed_units": ["unit"],
                "default_unit": "unit",
                "active": True,
            }
        )
        omelette = self.db.recipes.insert_one(
            {
                "name": "ZZ Friday Omelette",
                "name_id": "zz_friday_omelette",
                "servings": 2,
                "active": True,
                "ingredients": [
                    {
                        "product_id": egg.inserted_id,
                        "quantity": 4,
                        "unit": "unit",
                    }
                ],
            }
        )
        plan = self.db.meal_plans.find_one({"_id": self.plan_id})
        days = list(plan["days"])
        for day in days:
            if day["date"].date() == date(2026, 10, 30):
                day["meals"].append(
                    {
                        "recipe_id": omelette.inserted_id,
                        "meal_type": "breakfast",
                        "servings": 2,
                    }
                )
        self.db.meal_plans.update_one(
            {"_id": self.plan_id},
            {"$set": {"days": days}},
        )

        refreshed = self.client.post(f"/shopping-lists/{saved['_id']}/refresh/")
        self.assertRedirects(refreshed, f"/shopping-lists/{saved['_id']}/")
        updated = self.db.shopping_lists.find_one({"_id": saved["_id"]})
        product_ids = {item["product_id"] for item in updated["items"]}
        self.assertIn(egg.inserted_id, product_ids)
        self.assertEqual(len(updated["items"]), 3)
        detail = self.client.get(f"/shopping-lists/{saved['_id']}/")
        self.assertContains(detail, "ZZ Egg")

