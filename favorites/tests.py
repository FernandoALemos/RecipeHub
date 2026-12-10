from bson import ObjectId
from django.contrib.auth.hashers import make_password
from django.test import Client, TestCase

from config.mongo import get_db
from core.store import ensure_indexes
from users.documents import build_user_document


class FavoriteTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()
        self._password = "ComplexPassphrase99"
        self.owner = self.db.users.insert_one(
            build_user_document(
                username="zz_fav_owner",
                email="zz_fav_owner@example.com",
                password_hash=make_password(self._password),
                role="user",
            )
        ).inserted_id
        self.other = self.db.users.insert_one(
            build_user_document(
                username="zz_fav_other",
                email="zz_fav_other@example.com",
                password_hash=make_password(self._password),
                role="admin",
            )
        ).inserted_id
        self.recipe = self.db.recipes.insert_one(
            {
                "name": "ZZ Favorite Salmon",
                "name_id": "zz_favorite_salmon",
                "servings": 2,
                "difficulty": "easy",
                "prep_time_minutes": 10,
                "cook_time_minutes": 15,
                "active": True,
                "category_ids": [],
                "ingredients": [],
                "steps": [],
            }
        ).inserted_id
        self.product = self.db.products.insert_one(
            {
                "name": "ZZ Favorite Banana",
                "name_id": "zz_favorite_banana",
                "allowed_units": ["unit"],
                "default_unit": "unit",
                "active": True,
            }
        ).inserted_id

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        users = list(self.db.users.find({"username": {"$regex": r"^zz_fav_"}}, {"_id": 1}))
        user_ids = [user["_id"] for user in users]
        if user_ids:
            self.db.favorites.delete_many({"user_id": {"$in": user_ids}})
        self.db.recipes.delete_many({"name_id": {"$regex": r"^zz_favorite_"}})
        self.db.products.delete_many({"name_id": {"$regex": r"^zz_favorite_"}})
        self.db.users.delete_many({"username": {"$regex": r"^zz_fav_"}})

    def _login(self, username="zz_fav_owner"):
        response = self.client.post(
            "/login/",
            {"identifier": username, "password": self._password},
        )
        self.assertEqual(response.status_code, 302)

    def test_nav_places_favorites_between_recipes_and_meal_plans(self):
        response = self.client.get("/")
        self.assertContains(response, "Favorites")
        self.assertContains(response, 'href="/favorites/"')
        html = response.content.decode("utf-8")
        self.assertLess(html.find('href="/recipes/"'), html.find('href="/favorites/"'))
        self.assertLess(html.find('href="/favorites/"'), html.find('href="/meal-plans/"'))

    def test_guest_favorites_page_asks_to_sign_in(self):
        response = self.client.get("/favorites/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

    def test_guest_toggle_requires_login(self):
        response = self.client.post(
            "/favorites/toggle/",
            {"target_type": "recipe", "target_id": str(self.recipe)},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.db.favorites.count_documents({"target_id": self.recipe}), 0)
        page = self.client.get("/recipes/?q=ZZ Favorite Salmon")
        self.assertContains(page, "data-favorite-toggle")
        self.assertContains(page, 'id="loginRequiredModal"')
        self.assertContains(page, "fa-regular fa-heart")

    def test_user_can_save_recipe_and_product_favorites(self):
        self._login()
        added = self.client.post(
            "/favorites/toggle/",
            {"target_type": "recipe", "target_id": str(self.recipe)},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(added.status_code, 200)
        self.assertTrue(added.json()["favorite"])
        saved = self.db.favorites.find_one({"user_id": self.owner, "target_id": self.recipe})
        self.assertEqual(saved["target_type"], "recipe")
        self.assertEqual(saved["user_id"], self.owner)
        self.assertIn("created_at", saved)

        product = self.client.post(
            "/favorites/toggle/",
            {"target_type": "product", "target_id": str(self.product)},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertTrue(product.json()["favorite"])

        recipes_page = self.client.get("/favorites/")
        self.assertContains(recipes_page, "Your Favorites")
        self.assertContains(recipes_page, "ZZ Favorite Salmon")
        self.assertContains(recipes_page, "fa-solid fa-heart")
        self.assertNotContains(recipes_page, "ZZ Favorite Banana")

        products_page = self.client.get("/favorites/?tab=products")
        self.assertContains(products_page, "ZZ Favorite Banana")
        self.assertNotContains(products_page, "ZZ Favorite Salmon")

        listing = self.client.get("/recipes/?q=ZZ Favorite Salmon")
        self.assertContains(listing, "is-favorite")

        removed = self.client.post(
            "/favorites/toggle/",
            {"target_type": "recipe", "target_id": str(self.recipe)},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertFalse(removed.json()["favorite"])
        self.assertIsNone(
            self.db.favorites.find_one({"user_id": self.owner, "target_id": self.recipe})
        )

    def test_favorites_stay_private_to_each_user(self):
        self._login()
        self.client.post(
            "/favorites/toggle/",
            {"target_type": "recipe", "target_id": str(self.recipe)},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        other = Client()
        other.post("/login/", {"identifier": "zz_fav_other", "password": self._password})
        page = other.get("/favorites/")
        self.assertNotContains(page, "ZZ Favorite Salmon")
        listing = other.get("/recipes/?q=ZZ Favorite Salmon")
        self.assertNotContains(listing, "is-favorite")
        self.assertEqual(
            self.db.favorites.count_documents({"user_id": self.other, "target_id": self.recipe}),
            0,
        )
