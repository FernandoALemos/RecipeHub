from django.contrib.auth.hashers import check_password, make_password
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase
from pymongo.errors import DuplicateKeyError

from config.mongo import get_db
from core.store import ensure_indexes
from users.documents import build_user_document, find_by_email, find_by_username
from users.roles import DEFAULT_USER_ROLE, USER_ROLES
from users.validators import validate_password_requirements


class UsersCollectionTests(TestCase):
    def setUp(self):
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        self.db.users.delete_many(
            {
                "$or": [
                    {"username": {"$regex": r"^zz_"}},
                    {"email": {"$regex": r"^zz_"}},
                ]
            }
        )

    def test_users_have_unique_username_and_email_indexes(self):
        indexes = self.db.users.index_information()
        username = indexes.get("username_1")
        email = indexes.get("email_1")
        self.assertIsNotNone(username)
        self.assertIsNotNone(email)
        self.assertTrue(username.get("unique"))
        self.assertTrue(email.get("unique"))

    def test_build_user_document_shape_and_password_hash(self):
        password_hash = make_password("SecretPass123")
        document = build_user_document(
            username="  ZZ_Fernando  ",
            email="  ZZ_Fernando@Example.COM ",
            password_hash=password_hash,
            first_name="Fernando",
            last_name="Lemos",
        )
        self.assertEqual(document["username"], "ZZ_Fernando")
        self.assertEqual(document["email"], "zz_fernando@example.com")
        self.assertEqual(document["role"], DEFAULT_USER_ROLE)
        self.assertIn(document["role"], USER_ROLES)
        self.assertTrue(document["active"])
        self.assertEqual(document["password_hash"], password_hash)
        self.assertNotEqual(document["password_hash"], "SecretPass123")
        self.assertTrue(check_password("SecretPass123", document["password_hash"]))
        self.assertIn("created_at", document)
        self.assertIn("updated_at", document)
        self.assertNotIn("password", document)

    def test_username_and_email_unique_constraints(self):
        password_hash = make_password("SecretPass123")
        first = build_user_document(
            username="zz_unique_user",
            email="zz_unique@example.com",
            password_hash=password_hash,
        )
        self.db.users.insert_one(first)

        with self.assertRaises(DuplicateKeyError):
            self.db.users.insert_one(
                build_user_document(
                    username="zz_unique_user",
                    email="zz_other@example.com",
                    password_hash=password_hash,
                )
            )

        with self.assertRaises(DuplicateKeyError):
            self.db.users.insert_one(
                build_user_document(
                    username="zz_other_user",
                    email="zz_unique@example.com",
                    password_hash=password_hash,
                )
            )

        self.assertIsNotNone(find_by_username(self.db.users, "zz_unique_user"))
        self.assertIsNotNone(find_by_email(self.db.users, "ZZ_UNIQUE@EXAMPLE.COM"))


class RegisterViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        self.db.users.delete_many(
            {
                "$or": [
                    {"username": {"$regex": r"^zz_"}},
                    {"email": {"$regex": r"^zz_"}},
                ]
            }
        )

    def _payload(self, **overrides):
        payload = {
            "username": "zz_register_user",
            "email": "zz_register@example.com",
            "first_name": "Test",
            "last_name": "User",
            "password": "ComplexPassphrase99!",
            "confirm_password": "ComplexPassphrase99!",
        }
        payload.update(overrides)
        return payload

    def test_register_valid_user(self):
        response = self.client.post("/register/", self._payload(), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Account created successfully.")
        saved = self.db.users.find_one({"username": "zz_register_user"})
        self.assertIsNotNone(saved)
        self.assertEqual(saved["email"], "zz_register@example.com")
        self.assertEqual(saved["role"], "user")
        self.assertTrue(saved["active"])
        self.assertIn("password_hash", saved)
        self.assertNotIn("password", saved)
        self.assertNotEqual(saved["password_hash"], "ComplexPassphrase99!")
        self.assertTrue(check_password("ComplexPassphrase99!", saved["password_hash"]))
        self.assertEqual(response.redirect_chain, [("/", 302)])
        self.assertEqual(self.client.session["user_id"], str(saved["_id"]))
        self.assertContains(response, "zz_register_user")
        self.assertNotContains(response, 'href="/login/"')

    def test_register_rejects_duplicate_username(self):
        self.client.post("/register/", self._payload())
        response = self.client.post(
            "/register/",
            self._payload(email="zz_other_register@example.com"),
        )
        self.assertContains(response, "Username already exists.")
        self.assertEqual(self.db.users.count_documents({"username": "zz_register_user"}), 1)

    def test_register_rejects_duplicate_email(self):
        self.client.post("/register/", self._payload())
        response = self.client.post(
            "/register/",
            self._payload(username="zz_register_user_2"),
        )
        self.assertContains(response, "Email already registered.")
        self.assertEqual(
            self.db.users.count_documents({"email": "zz_register@example.com"}),
            1,
        )

    def test_register_rejects_password_mismatch(self):
        response = self.client.post(
            "/register/",
            self._payload(confirm_password="DifferentPass99"),
        )
        self.assertContains(response, "Passwords do not match.")
        self.assertIsNone(self.db.users.find_one({"username": "zz_register_user"}))

    def test_register_rejects_weak_password(self):
        response = self.client.post(
            "/register/",
            self._payload(password="12345678", confirm_password="12345678"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(self.db.users.find_one({"username": "zz_register_user"}))
        self.assertContains(response, "at least one uppercase letter")
        self.assertContains(response, "at least one special character")

    def test_register_cannot_set_admin_role(self):
        response = self.client.post(
            "/register/",
            {**self._payload(), "role": "admin"},
            follow=True,
        )
        self.assertContains(response, "Account created successfully.")
        saved = self.db.users.find_one({"username": "zz_register_user"})
        self.assertEqual(saved["role"], "user")


class MakeAdminCommandTests(TestCase):
    def setUp(self):
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()
        self.db.users.insert_one(
            build_user_document(
                username="zz_promo_user",
                email="zz_promo@example.com",
                password_hash=make_password("ComplexPassphrase99"),
                first_name="Promo",
                last_name="User",
                role="user",
            )
        )

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        self.db.users.delete_many(
            {
                "$or": [
                    {"username": {"$regex": r"^zz_"}},
                    {"email": {"$regex": r"^zz_"}},
                ]
            }
        )

    def test_make_admin_promotes_existing_user(self):
        call_command("make_admin", "zz_promo_user")
        saved = self.db.users.find_one({"username": "zz_promo_user"})
        self.assertEqual(saved["role"], "admin")
        self.assertIn("updated_at", saved)

    def test_make_admin_is_idempotent(self):
        call_command("make_admin", "zz_promo_user")
        call_command("make_admin", "zz_promo_user")
        saved = self.db.users.find_one({"username": "zz_promo_user"})
        self.assertEqual(saved["role"], "admin")

    def test_make_admin_missing_user_raises(self):
        with self.assertRaises(CommandError):
            call_command("make_admin", "zz_does_not_exist")


class LoginViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()
        self.password = "ComplexPassphrase99"
        self.db.users.insert_one(
            build_user_document(
                username="zz_login_user",
                email="zz_login@example.com",
                password_hash=make_password(self.password),
                first_name="Login",
                last_name="User",
            )
        )

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        self.db.users.delete_many(
            {
                "$or": [
                    {"username": {"$regex": r"^zz_"}},
                    {"email": {"$regex": r"^zz_"}},
                ]
            }
        )

    def test_login_page_skips_password_rules_and_offers_remember_me(self):
        response = self.client.get("/login/")
        self.assertContains(response, "Welcome back!")
        self.assertContains(response, "Remember me")
        self.assertNotContains(response, "Forgot password?")
        self.assertContains(response, "Create an account")
        self.assertContains(response, 'data-reveal="login-password"')
        self.assertNotContains(response, "At least 8 characters")
        self.assertNotContains(response, "At least one uppercase letter")

    def test_login_accepts_a_password_created_before_the_new_rules(self):
        response = self.client.post(
            "/login/",
            {"identifier": "zz_login_user", "password": self.password},
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotContains(response, "at least one special character", status_code=302)

    def test_remember_me_keeps_the_session(self):
        remembered = self.client.post(
            "/login/",
            {
                "identifier": "zz_login_user",
                "password": self.password,
                "remember": "1",
            },
        )
        self.assertEqual(remembered.status_code, 302)
        self.assertFalse(self.client.session.get_expire_at_browser_close())
        self.assertGreaterEqual(self.client.session.get_expiry_age(), 60 * 60 * 24 * 13)

        self.client.post("/logout/")
        closed = self.client.post(
            "/login/",
            {"identifier": "zz_login_user", "password": self.password},
        )
        self.assertEqual(closed.status_code, 302)
        self.assertTrue(self.client.session.get_expire_at_browser_close())

    def test_login_returns_to_the_requested_page(self):
        prompt = self.client.get("/login/?next=/profile/")
        self.assertContains(prompt, 'name="next" value="/profile/"')

        continued = self.client.post(
            "/login/",
            {
                "identifier": "zz_login_user",
                "password": self.password,
                "next": "/profile/",
            },
            follow=True,
        )
        self.assertEqual(continued.redirect_chain, [("/profile/", 302)])
        self.assertContains(continued, "zz_login@example.com")

        self.client.post("/logout/")
        external = self.client.post(
            "/login/",
            {
                "identifier": "zz_login_user",
                "password": self.password,
                "next": "https://example.com",
            },
        )
        self.assertRedirects(external, "/", fetch_redirect_response=False)

    def test_login_with_username_and_correct_password(self):
        response = self.client.post(
            "/login/",
            {"identifier": "zz_login_user", "password": self.password},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Logged in successfully.")
        self.assertContains(response, "zz_login_user")
        self.assertNotContains(response, ">Sign In</a>")
        user = self.db.users.find_one({"username": "zz_login_user"})
        self.assertEqual(self.client.session.get("user_id"), str(user["_id"]))

    def test_login_with_email_and_correct_password(self):
        response = self.client.post(
            "/login/",
            {"identifier": "ZZ_LOGIN@EXAMPLE.COM", "password": self.password},
            follow=True,
        )
        self.assertContains(response, "Logged in successfully.")
        user = self.db.users.find_one({"username": "zz_login_user"})
        self.assertEqual(self.client.session.get("user_id"), str(user["_id"]))

    def test_login_rejects_wrong_password(self):
        response = self.client.post(
            "/login/",
            {"identifier": "zz_login_user", "password": "WrongPassphrase99"},
        )
        self.assertContains(response, "Invalid credentials.")
        self.assertIsNone(self.client.session.get("user_id"))

    def test_login_rejects_unknown_user(self):
        response = self.client.post(
            "/login/",
            {"identifier": "zz_nobody", "password": self.password},
        )
        self.assertContains(response, "Invalid credentials.")
        self.assertIsNone(self.client.session.get("user_id"))

    def test_login_rejects_inactive_user(self):
        self.db.users.update_one(
            {"username": "zz_login_user"},
            {"$set": {"active": False}},
        )
        response = self.client.post(
            "/login/",
            {"identifier": "zz_login_user", "password": self.password},
        )
        self.assertContains(response, "Account is inactive.")
        self.assertIsNone(self.client.session.get("user_id"))


class ProfileLogoutAndAdminListTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.db = get_db()
        ensure_indexes(self.db)
        self._cleanup()
        self.password = "ComplexPassphrase99"
        self.db.users.insert_one(
            build_user_document(
                username="zz_plain_user",
                email="zz_plain@example.com",
                password_hash=make_password(self.password),
                first_name="Plain",
                last_name="User",
                role="user",
            )
        )
        self.db.users.insert_one(
            build_user_document(
                username="zz_admin_user",
                email="zz_admin@example.com",
                password_hash=make_password(self.password),
                first_name="Admin",
                last_name="User",
                role="admin",
            )
        )

    def tearDown(self):
        self._cleanup()

    def _cleanup(self):
        owners = list(
            self.db.users.find(
                {
                    "$or": [
                        {"username": {"$regex": r"^zz_"}},
                        {"email": {"$regex": r"^zz_"}},
                    ]
                },
                {"_id": 1},
            )
        )
        owner_ids = [owner["_id"] for owner in owners]
        if owner_ids:
            self.db.recipes.delete_many({"user_id": {"$in": owner_ids}})
            self.db.meal_plans.delete_many({"user_id": {"$in": owner_ids}})
            self.db.shopping_lists.delete_many({"user_id": {"$in": owner_ids}})
        self.db.recipes.delete_many({"name_id": {"$regex": r"^zz_"}})
        self.db.users.delete_many(
            {
                "$or": [
                    {"username": {"$regex": r"^zz_"}},
                    {"email": {"$regex": r"^zz_"}},
                ]
            }
        )

    def _login(self, username):
        response = self.client.post(
            "/login/",
            {"identifier": username, "password": self.password},
        )
        self.assertEqual(response.status_code, 302)

    def test_profile_requires_login(self):
        response = self.client.get("/profile/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_profile_shows_current_user(self):
        self._login("zz_plain_user")
        response = self.client.get("/profile/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "My Profile")
        self.assertContains(response, "zz_plain_user")
        self.assertContains(response, "@zz_plain_user")
        self.assertContains(response, "••••••@example.com")
        self.assertNotContains(response, "zz_plain@example.com")
        self.assertContains(response, "User")
        self.assertContains(response, "profile-hero-card")
        self.assertContains(response, "profile-avatar-initials")
        self.assertContains(response, "PU")
        self.assertContains(response, "profileImageModal")
        self.assertContains(response, "My Recipes")
        self.assertContains(response, "Member since")
        self.assertContains(response, "Change password")
        self.assertNotContains(response, "password_hash")

    def test_profile_shows_activity_counts_for_current_user(self):
        user = self.db.users.find_one({"username": "zz_plain_user"})
        other = self.db.users.find_one({"username": "zz_admin_user"})
        self.db.recipes.insert_one(
            {
                "name": "ZZ Profile Recipe",
                "name_id": "zz_profile_recipe",
                "user_id": user["_id"],
                "active": True,
            }
        )
        self.db.meal_plans.insert_one(
            {
                "name": "ZZ Profile Plan",
                "user_id": user["_id"],
                "status": "active",
            }
        )
        self.db.meal_plans.insert_one(
            {
                "name": "ZZ Other Plan",
                "user_id": other["_id"],
                "status": "active",
            }
        )
        self.db.shopping_lists.insert_one(
            {
                "name": "ZZ Profile Shop",
                "user_id": user["_id"],
            }
        )
        self.db.shopping_lists.insert_one(
            {
                "name": "ZZ Profile Shop 2",
                "user_id": user["_id"],
            }
        )
        self._login("zz_plain_user")
        response = self.client.get("/profile/")
        self.assertContains(response, "My Recipes")
        self.assertContains(response, "Meal Plans")
        self.assertContains(response, "Shopping Lists")
        # Counts appear as the stat values for this user only.
        self.assertRegex(response.content.decode(), r"My Recipes</span>\s*<span[^>]*>1</span>")
        self.assertRegex(response.content.decode(), r"Meal Plans</span>\s*<span[^>]*>1</span>")
        self.assertRegex(
            response.content.decode(),
            r"Shopping Lists</span>\s*<span[^>]*>2</span>",
        )

    def test_profile_shows_generic_avatar_without_name(self):
        self.db.users.update_one(
            {"username": "zz_plain_user"},
            {"$set": {"first_name": "", "last_name": ""}},
        )
        self._login("zz_plain_user")
        response = self.client.get("/profile/")
        self.assertContains(response, "profile-avatar-generic")
        self.assertNotContains(response, "profile-avatar-initials")

    def test_user_can_upload_and_remove_own_profile_image(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is required for upload tests")

        from io import BytesIO

        from django.core.files.uploadedfile import SimpleUploadedFile

        self._login("zz_plain_user")
        buffer = BytesIO()
        Image.new("RGB", (48, 48), color=(40, 120, 200)).save(buffer, format="PNG")
        upload = SimpleUploadedFile(
            "avatar.png",
            buffer.getvalue(),
            content_type="image/png",
        )
        response = self.client.post(
            "/profile/image/",
            {"image_file": upload},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        saved = self.db.users.find_one({"username": "zz_plain_user"})
        self.assertEqual(saved["image"]["source"], "upload")
        self.assertTrue(str(saved["image"]["path"]).startswith("users/"))
        self.assertContains(response, "profile-avatar-photo")
        self.assertContains(response, saved["image"]["path"])

        cleared = self.client.post(
            "/profile/image/",
            {"image_clear": "on"},
            follow=True,
        )
        self.assertEqual(cleared.status_code, 200)
        after = self.db.users.find_one({"username": "zz_plain_user"})
        self.assertEqual(
            after.get("image"),
            {"source": None, "path": None, "url": None},
        )
        self.assertContains(cleared, "profile-avatar-initials")

    def test_profile_image_rejects_external_url_only(self):
        self._login("zz_plain_user")
        response = self.client.post(
            "/profile/image/",
            {"image_url": "https://example.com/avatar.jpg"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        saved = self.db.users.find_one({"username": "zz_plain_user"})
        self.assertFalse((saved.get("image") or {}).get("source"))

    def test_logout_clears_session(self):
        self._login("zz_plain_user")
        self.assertIsNotNone(self.client.session.get("user_id"))
        response = self.client.post("/logout/", follow=True)
        self.assertContains(response, "Logged out successfully.")
        self.assertIsNone(self.client.session.get("user_id"))
        self.assertContains(response, "Sign In")

    def test_users_list_requires_admin(self):
        self._login("zz_plain_user")
        response = self.client.get("/users/", follow=True)
        self.assertContains(response, "Admin access required.")
        self.assertNotContains(response, "zz_admin@example.com")

    def test_users_list_requires_login(self):
        response = self.client.get("/users/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_admin_can_list_and_view_users(self):
        self._login("zz_admin_user")
        response = self.client.get("/users/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "zz_plain_user")
        self.assertContains(response, "zz_admin_user")

        detail = self.client.get("/users/zz_plain_user/")
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "zz_plain@example.com")
        self.assertNotContains(detail, "password_hash")

    def test_users_list_filters_by_role_and_search(self):
        self._login("zz_admin_user")
        response = self.client.get("/users/", {"role": "user", "q": "plain"})
        self.assertContains(response, "zz_plain_user")
        self.assertContains(response, "<strong>zz_plain_user</strong>")
        self.assertNotContains(response, "<strong>zz_admin_user</strong>")
        self.assertNotContains(response, "zz_admin@example.com")


class PasswordRequirementTests(TestCase):
    def test_examples(self):
        invalid = {
            "recipehub": "uppercase",
            "Recipehub": "two numbers",
            "Recipehub1!": "two numbers",
            "Recipehub12": "special character",
            "recipehub12!": "uppercase",
        }
        for password, fragment in invalid.items():
            errors = validate_password_requirements(password)
            self.assertTrue(errors, password)
            self.assertTrue(
                any(fragment in error for error in errors),
                (password, errors),
            )

        for password in ("Recipehub12!", "Recipe1@2", "Rec1pe2!"):
            self.assertEqual(validate_password_requirements(password), [], password)

    def test_register_page_lists_the_five_rules(self):
        response = self.client.get("/register/")
        self.assertContains(response, "At least 8 characters")
        self.assertContains(response, "At least one uppercase letter")
        self.assertContains(response, "At least two numbers")
        self.assertContains(response, "At least one special character")
        self.assertContains(response, "Passwords match")
        self.assertNotContains(response, "Not only numbers")
        self.assertContains(response, "0 of 5 requirements met")
