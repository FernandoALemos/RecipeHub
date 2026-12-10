from datetime import date, datetime, timezone
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.test import Client, TestCase

from config.mongo import get_db
from core.store import ensure_indexes
from meal_plans.documents import (
    build_meal_plan_document,
    format_week_period,
    format_week_range,
    monday_of,
    planned_meal_count,
)
from users.documents import build_user_document


class MealPlanDocumentTests(TestCase):
    def test_week_starts_on_monday(self):
        self.assertEqual(monday_of(date(2026, 10, 19)), date(2026, 10, 19))
        self.assertEqual(monday_of(date(2026, 10, 21)), date(2026, 10, 19))
        self.assertEqual(monday_of(date(2026, 10, 25)), date(2026, 10, 19))

    def test_week_range_label(self):
        self.assertEqual(format_week_range(date(2026, 10, 19)), "Oct 19 – 25, 2026")
        self.assertEqual(format_week_range(date(2026, 10, 26)), "Oct 26 – Nov 1, 2026")
        self.assertEqual(format_week_period(date(2026, 10, 21)), "October 19–25, 2026")
        self.assertEqual(format_week_period(date(2026, 10, 26)), "October 26–November 1, 2026")
        self.assertEqual(
            format_week_period(date(2026, 12, 28)),
            "December 28, 2026–January 3, 2027",
        )

    def test_new_plan_belongs_to_the_session_user(self):
        user_id = "owner-id"
        document = build_meal_plan_document(
            user_id=user_id,
            name="  Current Week  ",
            start=date(2026, 10, 21),
            now=datetime(2026, 10, 20, tzinfo=timezone.utc),
        )
        self.assertEqual(document["user_id"], user_id)
        self.assertEqual(document["name"], "Current Week")
        self.assertEqual(document["start_date"].date(), date(2026, 10, 19))
        self.assertEqual(document["days"], [])
        self.assertEqual(document["status"], "active")
        self.assertEqual(planned_meal_count(document), 0)
        from meal_plans.documents import present_meal_plan

        document["_id"] = "preview-id"
        presented = present_meal_plan(document)
        self.assertEqual(len(presented["week_days"]), 7)
        self.assertEqual(presented["week_days"][0]["short"], "Mon")
        self.assertFalse(any(day["has_meals"] for day in presented["week_days"]))


class MealPlanDemoTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_guest_sees_sample_week_and_login_modal(self):
        response = self.client.get("/meal-plans/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sample week")
        self.assertContains(response, "Oatmeal with berries")
        self.assertContains(response, "Example")
        self.assertContains(response, 'id="loginRequiredModal"')
        self.assertContains(response, "fa-lock")
        self.assertContains(response, "Sign in to continue")
        self.assertContains(response, "Create Meal Plan")
        self.assertContains(response, 'data-bs-target="#loginRequiredModal"')
        self.assertNotContains(response, 'href="/meal-plans/create/"')
        self.assertContains(response, 'href="/login/?next=/meal-plans/"')
        self.assertContains(response, ">Sign In<")
        self.assertContains(response, 'href="/register/"')
        self.assertContains(response, ">Create an Account<")
        self.assertNotContains(response, "Your meal plans")

    def test_guest_cannot_open_or_save_the_create_form(self):
        for method in ("get", "post"):
            response = getattr(self.client, method)(
                "/meal-plans/create/",
                {"name": "Sneaky plan", "start_date": "2026-10-19"},
            )
            self.assertEqual(response.status_code, 302)
            self.assertIn("/login/", response.url)
            self.assertIn("next=/meal-plans/create/", response.url)

    def test_guest_cannot_post_the_public_list(self):
        response = self.client.post("/meal-plans/")
        self.assertEqual(response.status_code, 405)

    def test_signed_in_user_gets_a_create_link_instead_of_the_modal(self):
        user = {"_id": "ada-id", "username": "ada", "active": True, "role": "user"}
        with (
            patch("meal_plans.views.get_current_user", return_value=user),
            patch("users.context_processors.get_current_user", return_value=user),
            patch("meal_plans.views.load_plans", return_value=[]),
        ):
            response = self.client.get("/meal-plans/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your Meal Plans")
        self.assertContains(response, "Plan your week. Eat better.")
        self.assertContains(response, "Organize your meals, discover recipes and simplify your grocery shopping.")
        self.assertContains(response, "Total plans")
        self.assertContains(response, "Active plans")
        self.assertContains(response, "Planned meals")
        self.assertContains(response, "All plans")
        self.assertContains(response, 'href="/meal-plans/create/"')
        self.assertContains(response, "Sample week")
        self.assertNotContains(response, 'id="loginRequiredModal"')
        self.assertNotContains(response, "Sign In")

    def test_signed_in_user_with_plans_hides_the_sample(self):
        user = {"_id": "ada-id", "username": "ada", "active": True, "role": "user"}
        plans = [
            {
                "id": "1",
                "name": "Current Week",
                "status": "active",
                "status_label": "Active",
                "range_label": "Oct 19 – 25, 2026",
                "meal_count": 12,
                "meal_label": "12 planned meals",
            }
        ]
        with (
            patch("meal_plans.views.get_current_user", return_value=user),
            patch("users.context_processors.get_current_user", return_value=user),
            patch("meal_plans.views.load_plans", return_value=plans),
        ):
            response = self.client.get("/meal-plans/")
        self.assertContains(response, "Current Week")
        self.assertContains(response, "Oct 19 – 25, 2026")
        self.assertContains(response, "fa-eye")
        self.assertContains(response, "fa-pen-to-square")
        self.assertContains(response, "fa-box-archive")
        self.assertContains(response, "View plan")
        self.assertContains(response, 'data-bs-title="Edit"')
        self.assertContains(response, 'data-bs-title="Archive"')
        self.assertContains(response, "12 planned meals")
        self.assertContains(response, "7 days")
        self.assertNotContains(response, "Sample week")
        self.assertNotContains(response, "You don't have any meal plans yet.")

    def test_home_and_nav_link_to_meal_plans(self):
        response = self.client.get("/")
        self.assertContains(response, 'href="/meal-plans/"')
        self.assertContains(response, "Meal Plans")
        self.assertContains(response, "Shopping Lists")
        self.assertContains(response, 'href="/shopping-lists/"')


class MealPlanCreateTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()
        self._password = "ComplexPassphrase99"
        self.db.users.insert_one(
            build_user_document(
                username="zz_meal_owner",
                email="zz_meal_owner@example.com",
                password_hash=make_password(self._password),
                role="user",
            )
        )
        other = self.db.users.insert_one(
            build_user_document(
                username="zz_meal_other",
                email="zz_meal_other@example.com",
                password_hash=make_password(self._password),
                role="admin",
            )
        )
        self.other_id = other.inserted_id
        login = self.client.post(
            "/login/",
            {"identifier": "zz_meal_owner", "password": self._password},
        )
        self.assertEqual(login.status_code, 302)

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        owners = list(
            self.db.users.find(
                {"username": {"$regex": r"^zz_meal_"}},
                {"_id": 1},
            )
        )
        owner_ids = [owner["_id"] for owner in owners]
        if owner_ids:
            self.db.meal_plans.delete_many({"user_id": {"$in": owner_ids}})
        self.db.meal_plans.delete_many({"name": {"$regex": r"^ZZ "}})
        self.db.recipes.delete_many({"name_id": {"$regex": r"^zz_"}})
        self.db.users.delete_many({"username": {"$regex": r"^zz_meal_"}})

    def test_create_saves_only_the_signed_in_users_plan(self):
        response = self.client.post(
            "/meal-plans/create/",
            {"name": "ZZ Current Week", "start_date": "2026-10-21"},
        )
        self.assertRedirects(response, "/meal-plans/")
        owner = self.db.users.find_one({"username": "zz_meal_owner"})
        saved = self.db.meal_plans.find_one({"name": "ZZ Current Week"})
        self.assertEqual(saved["user_id"], owner["_id"])
        self.assertNotEqual(saved["user_id"], self.other_id)
        self.assertEqual(saved["start_date"].date(), date(2026, 10, 19))
        self.assertEqual(saved["days"], [])
        self.assertEqual(saved["status"], "active")
        self.assertNotIn("user_id", response.wsgi_request.POST)

        listed = self.client.get("/meal-plans/")
        self.assertContains(listed, "ZZ Current Week")
        self.assertContains(listed, "Oct 19 – 25, 2026")
        self.assertContains(listed, "fa-eye")
        self.assertContains(listed, "fa-box-archive")
        self.assertContains(listed, "0 planned meals")
        self.assertContains(listed, "meal-plan-week")
        self.assertContains(listed, "Mon")
        self.assertContains(listed, "Sun")
        self.assertNotContains(listed, "Sample week")
        self.assertNotContains(listed, 'id="loginRequiredModal"')

        archived_only = self.client.get("/meal-plans/?status=archived")
        self.assertNotContains(archived_only, "ZZ Current Week")
        self.assertContains(archived_only, "No meal plans match this filter.")
        active_only = self.client.get("/meal-plans/?status=active")
        self.assertContains(active_only, "ZZ Current Week")

    def test_create_form_suggests_a_name_and_shows_the_week(self):
        response = self.client.get("/meal-plans/create/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="My Weekly Plan"')
        self.assertContains(
            response,
            "Your plan covers Monday through Sunday. Selecting another day automatically adjusts the date to Monday.",
        )
        self.assertContains(response, format_week_period(monday_of(date.today())))
        self.assertContains(response, "meal_plans/week_preview.js")
        self.assertContains(response, "Selected week")
        self.assertContains(response, "Plan ahead, eat better.")
        self.assertContains(response, "meal-plan-week-days")
        self.assertContains(response, "Back to plans")
        self.assertContains(response, "images/meal_plans/meal_prep.webp")

    def test_second_active_plan_for_the_same_week_is_rejected(self):
        self.client.post(
            "/meal-plans/create/",
            {"name": "ZZ First Week", "start_date": "2026-10-21"},
        )
        response = self.client.post(
            "/meal-plans/create/",
            {"name": "ZZ Second Week", "start_date": "2026-10-19"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "You already have an active plan for this week.")
        self.assertContains(response, "October 19–25, 2026")
        self.assertContains(response, 'value="2026-10-19"')
        self.assertEqual(
            self.db.meal_plans.count_documents({"name": {"$regex": r"^ZZ "}}),
            1,
        )

    def test_archived_plan_does_not_block_the_same_week(self):
        self.client.post(
            "/meal-plans/create/",
            {"name": "ZZ Archived Week", "start_date": "2026-10-19"},
        )
        self.db.meal_plans.update_one(
            {"name": "ZZ Archived Week"},
            {"$set": {"status": "archived"}},
        )
        response = self.client.post(
            "/meal-plans/create/",
            {"name": "ZZ Replacement Week", "start_date": "2026-10-22"},
        )
        self.assertRedirects(response, "/meal-plans/")
        self.assertEqual(
            self.db.meal_plans.count_documents({"name": {"$regex": r"^ZZ "}}),
            2,
        )

    def test_another_user_can_plan_the_same_week(self):
        self.client.post(
            "/meal-plans/create/",
            {"name": "ZZ Owner Week", "start_date": "2026-10-19"},
        )
        other = Client()
        other.post(
            "/login/",
            {"identifier": "zz_meal_other", "password": self._password},
        )
        response = other.post(
            "/meal-plans/create/",
            {"name": "ZZ Other Week", "start_date": "2026-10-21"},
        )
        self.assertRedirects(response, "/meal-plans/")
        owner = self.db.users.find_one({"username": "zz_meal_owner"})
        other_user = self.db.users.find_one({"username": "zz_meal_other"})
        self.assertEqual(
            self.db.meal_plans.count_documents(
                {"user_id": owner["_id"], "status": "active"}
            ),
            1,
        )
        self.assertEqual(
            self.db.meal_plans.count_documents(
                {"user_id": other_user["_id"], "status": "active"}
            ),
            1,
        )
        owner_list = self.client.get("/meal-plans/")
        self.assertContains(owner_list, "ZZ Owner Week")
        self.assertNotContains(owner_list, "ZZ Other Week")
        other_list = other.get("/meal-plans/")
        self.assertContains(other_list, "ZZ Other Week")
        self.assertNotContains(other_list, "ZZ Owner Week")

    def test_actions_only_touch_the_owners_plan(self):
        self.client.post(
            "/meal-plans/create/",
            {"name": "ZZ Private Week", "start_date": "2026-10-19"},
        )
        plan = self.db.meal_plans.find_one({"name": "ZZ Private Week"})
        plan_id = str(plan["_id"])
        detail = self.client.get(f"/meal-plans/{plan_id}/")
        self.assertContains(detail, "ZZ Private Week")
        self.assertContains(detail, "Monday")
        self.assertContains(detail, "Sunday")
        self.assertContains(detail, "Weekly Meal Calendar")
        self.assertContains(detail, "October 19 – 25, 2026")
        self.assertContains(detail, "Oct 19")
        self.assertContains(detail, "No meals planned")
        self.assertContains(detail, "Add Meal")
        self.assertContains(detail, "meal-week-scroll")
        self.assertContains(detail, "Back to meal plans")
        self.assertContains(detail, "Generate Shopping List")

        renamed = self.client.post(
            f"/meal-plans/{plan_id}/edit/",
            {"name": "ZZ Renamed Week", "start_date": "2026-10-21"},
        )
        self.assertRedirects(renamed, f"/meal-plans/{plan_id}/")
        self.assertEqual(
            self.db.meal_plans.find_one({"_id": plan["_id"]})["name"],
            "ZZ Renamed Week",
        )

        other = Client()
        other.post(
            "/login/",
            {"identifier": "zz_meal_other", "password": self._password},
        )
        self.assertEqual(other.get(f"/meal-plans/{plan_id}/").status_code, 404)
        self.assertEqual(other.post(f"/meal-plans/{plan_id}/archive/").status_code, 404)
        self.assertEqual(
            self.db.meal_plans.find_one({"_id": plan["_id"]})["status"],
            "active",
        )

        archived = self.client.post(f"/meal-plans/{plan_id}/archive/")
        self.assertRedirects(archived, "/meal-plans/")
        self.assertEqual(
            self.db.meal_plans.find_one({"_id": plan["_id"]})["status"],
            "archived",
        )
        listed = self.client.get("/meal-plans/")
        self.assertContains(listed, "Archived")
        self.assertContains(listed, "fa-rotate-left")
        self.assertContains(listed, 'data-bs-title="Reactivate"')
        self.assertNotContains(listed, "fa-box-archive")
        active_filter = self.client.get("/meal-plans/?status=active")
        self.assertNotContains(active_filter, "ZZ Renamed Week")
        archived_filter = self.client.get("/meal-plans/?status=archived")
        self.assertContains(archived_filter, "ZZ Renamed Week")

    def test_add_meal_stores_the_recipe_on_that_day(self):
        self.client.post(
            "/meal-plans/create/",
            {"name": "ZZ Calendar Week", "start_date": "2026-10-19"},
        )
        plan = self.db.meal_plans.find_one({"name": "ZZ Calendar Week"})
        plan_id = str(plan["_id"])
        recipe = self.db.recipes.insert_one(
            {
                "name": "ZZ Calendar Soup",
                "name_id": "zz_calendar_soup",
                "servings": 4,
                "active": True,
            }
        )
        inactive = self.db.recipes.insert_one(
            {
                "name": "ZZ Hidden Soup",
                "name_id": "zz_hidden_soup",
                "servings": 2,
                "active": False,
            }
        )
        added = self.client.post(
            f"/meal-plans/{plan_id}/meals/",
            {
                "date": "2026-10-21",
                "meal_type": "lunch",
                "recipe_id": str(recipe.inserted_id),
                "servings": "2",
            },
        )
        self.assertRedirects(added, f"/meal-plans/{plan_id}/")
        saved = self.db.meal_plans.find_one({"_id": plan["_id"]})
        self.assertEqual(len(saved["days"]), 1)
        self.assertEqual(saved["days"][0]["date"].date(), date(2026, 10, 21))
        meal = saved["days"][0]["meals"][0]
        self.assertEqual(meal["recipe_id"], recipe.inserted_id)
        self.assertEqual(meal["meal_type"], "lunch")
        self.assertEqual(meal["servings"], 2)
        detail = self.client.get(f"/meal-plans/{plan_id}/")
        self.assertContains(detail, "ZZ Calendar Soup")
        self.assertContains(detail, "Lunch")
        self.assertContains(detail, "2 servings")
        self.assertContains(detail, "Wednesday")
        self.assertContains(detail, "meal-card-image")
        self.assertContains(detail, "placeholders/recipe_default.webp")
        self.assertContains(detail, "is-lunch")

        outside = self.client.post(
            f"/meal-plans/{plan_id}/meals/",
            {
                "date": "2026-10-18",
                "meal_type": "dinner",
                "recipe_id": str(recipe.inserted_id),
                "servings": "1",
            },
        )
        self.assertRedirects(outside, f"/meal-plans/{plan_id}/")
        self.assertEqual(len(self.db.meal_plans.find_one({"_id": plan["_id"]})["days"]), 1)

        hidden = self.client.post(
            f"/meal-plans/{plan_id}/meals/",
            {
                "date": "2026-10-22",
                "meal_type": "dinner",
                "recipe_id": str(inactive.inserted_id),
                "servings": "2",
            },
        )
        self.assertRedirects(hidden, f"/meal-plans/{plan_id}/")
        self.assertEqual(len(self.db.meal_plans.find_one({"_id": plan["_id"]})["days"]), 1)

        other = Client()
        other.post("/login/", {"identifier": "zz_meal_other", "password": self._password})
        stolen = other.post(
            f"/meal-plans/{plan_id}/meals/",
            {
                "date": "2026-10-22",
                "meal_type": "dinner",
                "recipe_id": str(recipe.inserted_id),
                "servings": "2",
            },
        )
        self.assertEqual(stolen.status_code, 404)

        removed = self.client.post(
            f"/meal-plans/{plan_id}/meals/remove/",
            {"date": "2026-10-21", "index": "0", "recipe_id": str(recipe.inserted_id)},
        )
        self.assertRedirects(removed, f"/meal-plans/{plan_id}/")
        self.assertEqual(self.db.meal_plans.find_one({"_id": plan["_id"]})["days"], [])

    def test_add_meal_accepts_several_recipes_for_one_meal_type(self):
        self.client.post(
            "/meal-plans/create/",
            {"name": "ZZ Several Recipes", "start_date": "2026-10-26"},
        )
        plan = self.db.meal_plans.find_one({"name": "ZZ Several Recipes"})
        plan_id = str(plan["_id"])
        first = self.db.recipes.insert_one(
            {"name": "ZZ Soup One", "name_id": "zz_soup_one", "servings": 4, "active": True}
        )
        second = self.db.recipes.insert_one(
            {"name": "ZZ Soup Two", "name_id": "zz_soup_two", "servings": 2, "active": True}
        )
        detail = self.client.get(f"/meal-plans/{plan_id}/")
        self.assertContains(detail, "Monday, October 26")
        self.assertContains(detail, "Search recipes")
        self.assertContains(detail, "Add to Plan")
        self.assertContains(detail, 'type="checkbox"')
        self.assertContains(detail, "meal-recipe-thumb")
        self.assertContains(detail, "Servings per recipe")
        self.assertContains(detail, "Clear selection")
        self.assertContains(detail, "0 recipes selected")
        added = self.client.post(
            f"/meal-plans/{plan_id}/meals/",
            {
                "date": "2026-10-26",
                "meal_type": "lunch",
                "servings": "2",
                "recipe_id": [str(first.inserted_id), str(second.inserted_id)],
            },
        )
        self.assertRedirects(added, f"/meal-plans/{plan_id}/")
        meals = self.db.meal_plans.find_one({"_id": plan["_id"]})["days"][0]["meals"]
        self.assertEqual(
            [meal["recipe_id"] for meal in meals],
            [first.inserted_id, second.inserted_id],
        )
        self.assertEqual({meal["meal_type"] for meal in meals}, {"lunch"})
        self.assertEqual({meal["servings"] for meal in meals}, {2})

    def test_blank_name_is_rejected(self):
        response = self.client.post(
            "/meal-plans/create/",
            {"name": "   ", "start_date": "2026-10-19"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Name is required.")
        self.assertEqual(self.db.meal_plans.count_documents({"name": ""}), 0)
