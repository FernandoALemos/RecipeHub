from io import BytesIO

from django.contrib.auth.hashers import make_password
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from config.mongo import get_db
from core.store import ensure_indexes
from products.images import product_image_url, variant_image_url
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
        self.assertContains(created, "Dairy")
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
        self.assertContains(listed, "product-grid-card")
        self.assertContains(listed, "products-grid")
        self.assertContains(listed, "data-products-layout")
        self.assertContains(listed, "data-product-view-btn")
        self.assertContains(listed, "placeholders/product_default.webp")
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

    def test_product_detail_falls_back_to_neutral_placeholder(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        product = self.db.products.find_one({"name_id": "zz_variant_milk"})
        resolved = product_image_url(product, dairy)
        self.assertIn("placeholders/product_default.webp", resolved)
        self.assertNotIn("product_categories/", resolved)
        detail = self.client.get("/products/zz_variant_milk/")
        self.assertContains(detail, "placeholders/product_default.webp")
        self.assertNotContains(detail, "product_categories/dairy.webp")
        self.assertContains(detail, "product-detail-image")

    def test_admin_can_set_product_image_url(self):
        response = self.client.post(
            "/products/zz_variant_milk/image/",
            {"image_url": "https://example.com/milk.jpg"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        saved = self.db.products.find_one({"name_id": "zz_variant_milk"})
        self.assertEqual(
            saved.get("image"),
            {
                "source": "url",
                "path": None,
                "url": "https://example.com/milk.jpg",
            },
        )
        detail = self.client.get("/products/zz_variant_milk/")
        self.assertContains(detail, "https://example.com/milk.jpg")
        self.assertContains(detail, "productImageModal")
        self.assertContains(detail, "Change image")

    def test_regular_user_cannot_change_product_image(self):
        self.db.products.update_one(
            {"name_id": "zz_variant_milk"},
            {
                "$set": {
                    "image": {
                        "source": "url",
                        "path": None,
                        "url": "https://example.com/keep-me.jpg",
                    }
                }
            },
        )
        user = Client()
        user.post("/login/", {"identifier": "zz_variant_user", "password": self._password})
        denied = user.post(
            "/products/zz_variant_milk/image/",
            {
                "image_url": "https://example.com/hijack.jpg",
                "image_clear": "on",
            },
        )
        self.assertRedirects(denied, "/")
        saved = self.db.products.find_one({"name_id": "zz_variant_milk"})
        self.assertEqual(
            saved.get("image"),
            {
                "source": "url",
                "path": None,
                "url": "https://example.com/keep-me.jpg",
            },
        )

    def test_variant_image_overrides_product_and_category(self):
        dairy = self.db.product_categories.find_one({"name_id": "dairy"})
        product = self.db.products.find_one({"name_id": "zz_variant_milk"})
        self.db.products.update_one(
            {"_id": product["_id"]},
            {
                "$set": {
                    "image": {
                        "source": "url",
                        "path": None,
                        "url": "https://example.com/product.jpg",
                    }
                }
            },
        )
        product = self.db.products.find_one({"_id": product["_id"]})
        self.client.post(
            "/products/zz_variant_milk/variants/",
            {"name": "ZZ Skim Image"},
        )
        variant = self.db.product_variants.find_one(
            {"product_id": product["_id"], "name_id": "zz_skim_image"}
        )
        self.assertEqual(
            variant_image_url(variant, product, dairy),
            "https://example.com/product.jpg",
        )
        self.db.product_variants.update_one(
            {"_id": variant["_id"]},
            {
                "$set": {
                    "image": {
                        "source": "url",
                        "path": None,
                        "url": "https://example.com/variant.jpg",
                    }
                }
            },
        )
        variant = self.db.product_variants.find_one({"_id": variant["_id"]})
        self.assertEqual(
            variant_image_url(variant, product, dairy),
            "https://example.com/variant.jpg",
        )

    def test_admin_can_set_variant_image_url(self):
        self.client.post(
            "/products/zz_variant_milk/variants/",
            {"name": "ZZ Image Variant"},
        )
        response = self.client.post(
            "/products/zz_variant_milk/variants/zz_image_variant/image/",
            {"image_url": "https://example.com/variant-milk.jpg"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        product = self.db.products.find_one({"name_id": "zz_variant_milk"})
        saved = self.db.product_variants.find_one(
            {"product_id": product["_id"], "name_id": "zz_image_variant"}
        )
        self.assertEqual(
            saved.get("image"),
            {
                "source": "url",
                "path": None,
                "url": "https://example.com/variant-milk.jpg",
            },
        )
        detail = self.client.get("/products/zz_variant_milk/")
        self.assertContains(detail, "variantImageModal")
        self.assertContains(detail, "data-variant-image-open")
        self.assertContains(detail, "https://example.com/variant-milk.jpg")

    def test_regular_user_cannot_change_variant_image(self):
        self.client.post(
            "/products/zz_variant_milk/variants/",
            {"name": "ZZ Guard Variant"},
        )
        product = self.db.products.find_one({"name_id": "zz_variant_milk"})
        self.db.product_variants.update_one(
            {"product_id": product["_id"], "name_id": "zz_guard_variant"},
            {
                "$set": {
                    "image": {
                        "source": "url",
                        "path": None,
                        "url": "https://example.com/keep-variant.jpg",
                    }
                }
            },
        )
        user = Client()
        user.post("/login/", {"identifier": "zz_variant_user", "password": self._password})
        denied = user.post(
            "/products/zz_variant_milk/variants/zz_guard_variant/image/",
            {"image_url": "https://example.com/hijack-variant.jpg"},
        )
        self.assertRedirects(denied, "/")
        saved = self.db.product_variants.find_one(
            {"product_id": product["_id"], "name_id": "zz_guard_variant"}
        )
        self.assertEqual(
            saved.get("image"),
            {
                "source": "url",
                "path": None,
                "url": "https://example.com/keep-variant.jpg",
            },
        )

    def test_admin_can_upload_product_image(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is required for upload tests")

        buffer = BytesIO()
        Image.new("RGB", (32, 32), color=(200, 40, 40)).save(buffer, format="PNG")
        upload = SimpleUploadedFile(
            "milk.png",
            buffer.getvalue(),
            content_type="image/png",
        )
        response = self.client.post(
            "/products/zz_variant_milk/image/",
            {"image_file": upload},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        saved = self.db.products.find_one({"name_id": "zz_variant_milk"})
        self.assertEqual(
            saved.get("image"),
            {
                "source": "upload",
                "path": "products/zz_variant_milk.webp",
                "url": None,
            },
        )
        from pathlib import Path

        from django.conf import settings

        self.assertTrue(
            (Path(settings.MEDIA_ROOT) / saved["image"]["path"]).is_file()
        )
        # Clear image
        self.client.post(
            "/products/zz_variant_milk/image/",
            {"image_clear": "on"},
            follow=True,
        )
        cleared = self.db.products.find_one({"name_id": "zz_variant_milk"})
        self.assertEqual(
            cleared.get("image"),
            {"source": None, "path": None, "url": None},
        )
