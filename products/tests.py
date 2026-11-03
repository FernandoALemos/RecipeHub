from django.contrib.auth.hashers import make_password
from django.test import Client, TestCase

from config.mongo import get_db
from core.store import ensure_indexes
from users.documents import build_user_document


class ProductVariantTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()
        self._password = "ComplexPassphrase99"
        self.db.users.insert_one(
            build_user_document(
                username="zz_variant_admin",
                email="zz_variant_admin@example.com",
                password_hash=make_password(self._password),
                role="admin",
            )
        )
        self.db.users.insert_one(
            build_user_document(
                username="zz_variant_user",
                email="zz_variant_user@example.com",
                password_hash=make_password(self._password),
                role="user",
            )
        )
        login = self.client.post(
            "/login/",
            {"identifier": "zz_variant_admin", "password": self._password},
        )
        self.assertEqual(login.status_code, 302)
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

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        products = list(self.db.products.find({"name_id": {"$regex": r"^zz_"}}, {"_id": 1}))
        if products:
            self.db.product_variants.delete_many(
                {"product_id": {"$in": [item["_id"] for item in products]}}
            )
        self.db.products.delete_many({"name_id": {"$regex": r"^zz_"}})
        self.db.users.delete_many({"username": {"$regex": r"^zz_variant_"}})

    def test_variants_live_on_the_product_sheet(self):
        created = self.client.post(
            "/products/zz_variant_milk/variants/",
            {"name": "Skimmed Milk"},
            follow=True,
        )
        self.assertContains(created, "Variant created successfully.")
        self.assertContains(created, "ZZ Variant Milk")
        self.assertContains(created, "Category: Dairy")
        self.assertContains(created, "1 variant")
        self.assertContains(created, "Skimmed Milk")
        self.assertContains(created, "fa-bottle-water")
        product = self.db.products.find_one({"name_id": "zz_variant_milk"})
        saved = self.db.product_variants.find_one(
            {"product_id": product["_id"], "name_id": "skimmed_milk"}
        )
        self.assertEqual(saved["product_id"], product["_id"])
        self.assertTrue(saved["active"])

        self.client.post("/products/zz_variant_milk/variants/", {"name": "ZZ Whole"})
        detail = self.client.get("/products/zz_variant_milk/")
        self.assertContains(detail, "2 variants")
        self.assertContains(detail, "ZZ Whole")
        listed = self.client.get("/products/?q=ZZ+Variant+Milk")
        self.assertContains(listed, 'href="/products/zz_variant_milk/"')

    def test_variant_name_is_unique_inside_one_product(self):
        milk = self.db.products.find_one({"name_id": "zz_variant_milk"})
        rice = self.db.products.find_one({"name_id": "zz_variant_rice"})
        self.client.post("/products/zz_variant_milk/variants/", {"name": "ZZ Skim"})
        duplicate = self.client.post(
            "/products/zz_variant_milk/variants/",
            {"name": "zz skim"},
        )
        self.assertContains(duplicate, "A variant with this name already exists.")
        self.assertEqual(
            self.db.product_variants.count_documents(
                {"product_id": milk["_id"], "name_id": "zz_skim"}
            ),
            1,
        )
        other = self.client.post(
            "/products/zz_variant_rice/variants/",
            {"name": "ZZ Skim"},
            follow=True,
        )
        self.assertContains(other, "Variant created successfully.")
        self.assertEqual(
            self.db.product_variants.count_documents(
                {"product_id": rice["_id"], "name_id": "zz_skim"}
            ),
            1,
        )

    def test_guests_see_only_active_variants(self):
        self.client.post("/products/zz_variant_milk/variants/", {"name": "ZZ Whole"})
        self.client.post("/products/zz_variant_milk/variants/", {"name": "ZZ Skim"})
        self.client.post(
            "/products/zz_variant_milk/variants/zz_skim/active/",
            {"active": "0"},
        )
        guest = Client()
        detail = guest.get("/products/zz_variant_milk/")
        self.assertContains(detail, "ZZ Whole")
        self.assertNotContains(detail, "ZZ Skim")
        self.assertContains(detail, "1 variant")
        self.assertNotContains(detail, "Add new")
        self.assertNotContains(detail, 'action="/products/zz_variant_milk/variants/"')
        hidden = guest.get("/products/zz_variant_milk/variants/zz_skim/edit/")
        self.assertEqual(hidden.status_code, 302)
        self.assertIn("/login/", hidden.url)

    def test_list_shows_variant_count_and_finds_variants_by_search(self):
        milk = self.db.products.find_one({"name_id": "zz_variant_milk"})
        self.client.post(
            "/products/zz_variant_milk/variants/",
            {"name": "ZZ Skim Search", "description": "Low fat milk"},
        )
        listed = self.client.get("/products/?q=ZZ+Variant+Milk")
        self.assertContains(listed, "1 variant")
        self.assertContains(listed, ">Variants<")
        found = self.client.get("/products/?q=ZZ+Skim+Search")
        self.assertContains(found, 'href="/products/zz_variant_milk/"')
        edited = self.client.post(
            "/products/zz_variant_milk/variants/zz_skim_search/edit/",
            {
                "name": "ZZ Skim Search",
                "description": "Almost no fat",
                "active": "on",
            },
            follow=True,
        )
        self.assertContains(edited, "Variant updated successfully.")
        self.assertContains(edited, "Almost no fat")
        saved = self.db.product_variants.find_one(
            {"product_id": milk["_id"], "name_id": "zz_skim_search"}
        )
        self.assertEqual(saved["description"], "Almost no fat")

    def test_only_staff_can_suspend_a_variant(self):
        milk = self.db.products.find_one({"name_id": "zz_variant_milk"})
        self.client.post("/products/zz_variant_milk/variants/", {"name": "ZZ Whole"})
        user = Client()
        user.post("/login/", {"identifier": "zz_variant_user", "password": self._password})
        denied = user.post(
            "/products/zz_variant_milk/variants/zz_whole/active/",
            {"active": "0"},
        )
        self.assertRedirects(denied, "/")
        self.assertTrue(
            self.db.product_variants.find_one(
                {"product_id": milk["_id"], "name_id": "zz_whole"}
            )["active"]
        )
        suspended = self.client.post(
            "/products/zz_variant_milk/variants/zz_whole/active/",
            {"active": "0"},
            follow=True,
        )
        self.assertContains(suspended, "Variant suspended successfully.")
        self.assertContains(suspended, "Inactive")
        self.assertFalse(
            self.db.product_variants.find_one(
                {"product_id": milk["_id"], "name_id": "zz_whole"}
            )["active"]
        )
