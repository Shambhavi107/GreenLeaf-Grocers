import csv
import io
import os
import random
import re
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app
from app.db import get_db, init_db
from app.services.reports import build_report_data, create_chart
from scripts.seed_data import create_sample_data


class GreenLeafAppTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-key",
                "DATABASE": str(Path(self.temp_dir.name) / "test.sqlite"),
            }
        )
        self.client = self.app.test_client()
        with self.app.app_context():
            init_db()
            db = get_db()
            self.admin_id = db.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                ("admin", generate_password_hash("admin-pass"), "admin"),
            ).lastrowid
            self.cashier_id = db.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                ("cashier", generate_password_hash("cashier-pass"), "cashier"),
            ).lastrowid
            self.product_id = self.add_product(
                "Green Apples", "Produce", "10.00", 20, 5
            )
            db.commit()

    def tearDown(self):
        self.temp_dir.cleanup()

    def add_product(self, name, category, price, stock, reorder, expiry=None):
        return get_db().execute(
            """
            INSERT INTO products
                (name, category, unit_price, stock_qty, reorder_level, expiry_date)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (name, category, price, stock, reorder, expiry),
        ).lastrowid

    def add_sale(self, sale_date, total_amount, items=(), discount_amount="0.00"):
        db = get_db()
        sale_id = db.execute(
            """
            INSERT INTO sales
                (sale_date, sale_time, user_id, discount_amount, total_amount)
            VALUES (?, '12:00:00', ?, ?, ?)
            """,
            (sale_date, self.admin_id, discount_amount, total_amount),
        ).lastrowid
        for product_id, quantity, price in items:
            db.execute(
                """
                INSERT INTO sale_items (sale_id, product_id, quantity, price)
                VALUES (?, ?, ?, ?)
                """,
                (sale_id, product_id, quantity, price),
            )
        return sale_id

    def csrf_token(self):
        with self.client.session_transaction() as session:
            token = session.get("_csrf_token")
        if token is None:
            page = self.client.get("/login")
            token = re.search(
                rb'<meta name="csrf-token" content="([^"]+)"', page.data
            ).group(1).decode()
        return token

    def post_with_csrf(self, path, data=None, **kwargs):
        form_data = dict(data or {})
        form_data.setdefault("csrf_token", self.csrf_token())
        return self.client.post(path, data=form_data, **kwargs)

    def login(self, username="admin", password="admin-pass"):
        return self.post_with_csrf(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=True,
        )

    def register(self, **overrides):
        registration_page = self.client.get("/register")
        token = re.search(
            rb'name="csrf_token" value="([^"]+)"', registration_page.data
        ).group(1).decode()
        data = {
            "full_name": "Riya Sharma",
            "username": "riya",
            "email": "riya@example.com",
            "password": "SecurePass123",
            "confirm_password": "SecurePass123",
            "role": "admin",
            "csrf_token": token,
        }
        data.update(overrides)
        return self.client.post("/register", data=data, follow_redirects=True)

    def test_login_page_is_available(self):
        response = self.client.get("/login")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Welcome back", response.data)

    def test_registration_creates_cashier_even_if_admin_role_is_submitted(self):
        response = self.register()
        self.assertIn(b"Account created. You can now sign in.", response.data)
        with self.app.app_context():
            account = get_db().execute(
                "SELECT full_name, username, email, password_hash, role "
                "FROM users WHERE username = 'riya'"
            ).fetchone()
            self.assertEqual(account["full_name"], "Riya Sharma")
            self.assertEqual(account["email"], "riya@example.com")
            self.assertEqual(account["role"], "cashier")
            self.assertTrue(
                check_password_hash(account["password_hash"], "SecurePass123")
            )

    def test_registration_rejects_duplicate_username_case_insensitively(self):
        response = self.register(username="ADMIN")
        self.assertIn(b"already in use", response.data)

    def test_registration_rejects_duplicate_email_case_insensitively(self):
        with self.app.app_context():
            db = get_db()
            db.execute(
                "UPDATE users SET email = 'owner@example.com' WHERE username = 'admin'"
            )
            db.commit()
        response = self.register(email="OWNER@EXAMPLE.COM")
        self.assertIn(b"already in use", response.data)

    def test_registration_rejects_weak_and_mismatched_passwords(self):
        weak = self.register(password="short", confirm_password="short")
        self.assertIn(b"between 8 and 128 characters", weak.data)
        mismatch = self.register(confirm_password="Different123")
        self.assertIn(b"Passwords do not match", mismatch.data)

    def test_registration_requires_csrf_token(self):
        response = self.client.post(
            "/register",
            data={
                "full_name": "New User",
                "username": "newuser",
                "email": "new@example.com",
                "password": "SecurePass123",
                "confirm_password": "SecurePass123",
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_production_requires_secret_and_disables_debug(self):
        with patch.dict(
            os.environ,
            {
                "GREENLEAF_ENV": "production",
                "FLASK_SECRET_KEY": "",
                "FLASK_DEBUG": "1",
            },
        ):
            with self.assertRaisesRegex(RuntimeError, "FLASK_SECRET_KEY"):
                create_app()

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(
                os.environ,
                {
                    "GREENLEAF_ENV": "production",
                    "FLASK_SECRET_KEY": "stable-production-key-with-more-than-32-characters",
                    "FLASK_DEBUG": "1",
                },
            ):
                app = create_app(
                    {
                        "DATABASE": str(Path(temp_dir) / "production.sqlite"),
                        "DEBUG": True,
                    }
                )
            self.assertFalse(app.config["DEBUG"])
            self.assertEqual(
                app.config["SECRET_KEY"],
                "stable-production-key-with-more-than-32-characters",
            )
            self.assertTrue(app.config["SESSION_COOKIE_SECURE"])

    def test_state_changing_routes_reject_missing_and_invalid_csrf_tokens(self):
        self.login()
        routes = (
            ("/billing/", {}),
            ("/products/new", {}),
            (f"/products/{self.product_id}/edit", {}),
            (f"/products/{self.product_id}/archive", {}),
            (f"/products/{self.product_id}/restore", {}),
            ("/products/import", {}),
            ("/logout", {}),
            ("/team/create", {}),
            (f"/team/{self.cashier_id}/promote", {}),
        )
        for path, data in routes:
            for token in (None, "invalid-token"):
                with self.subTest(path=path, token=token):
                    form_data = dict(data)
                    if token is not None:
                        form_data["csrf_token"] = token
                    response = self.client.post(
                        path, data=form_data, content_type=(
                            "multipart/form-data"
                            if path == "/products/import"
                            else None
                        )
                    )
                    self.assertEqual(response.status_code, 400)

        unauthenticated_client = self.app.test_client()
        self.assertEqual(
            unauthenticated_client.post("/login", data={}).status_code, 400
        )
        self.assertEqual(
            unauthenticated_client.post("/register", data={}).status_code, 400
        )

    def test_csrf_header_supports_javascript_style_requests(self):
        self.login()
        token = self.csrf_token()
        response = self.client.post(
            "/products/new",
            data={
                "name": "Header Token Pears",
                "category": "Produce",
                "unit_price": "10",
                "stock_qty": "5",
                "reorder_level": "1",
                "expiry_date": "",
            },
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            saved = get_db().execute(
                "SELECT 1 FROM products WHERE name = 'Header Token Pears'"
            ).fetchone()
            self.assertIsNotNone(saved)

    def test_post_forms_expose_csrf_tokens(self):
        self.assertIn(b'name="csrf_token"', self.client.get("/login").data)
        self.login()
        for path in (
            "/billing/",
            "/products/new",
            "/products/import",
            "/products/",
        ):
            with self.subTest(path=path):
                self.assertIn(b'name="csrf_token"', self.client.get(path).data)

    def test_existing_database_migration_preserves_legacy_account(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "legacy.sqlite"
            connection = sqlite3.connect(database)
            connection.execute(
                """
                CREATE TABLE users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('admin', 'cashier'))
                )
                """
            )
            connection.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                ("legacy-admin", generate_password_hash("legacy-pass"), "admin"),
            )
            connection.commit()
            connection.close()

            app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "migration-test",
                    "DATABASE": str(database),
                }
            )
            with app.app_context():
                init_db()
                account = get_db().execute(
                    "SELECT username, role, full_name, email FROM users"
                ).fetchone()
                self.assertEqual(account["username"], "legacy-admin")
                self.assertEqual(account["role"], "admin")
                self.assertEqual(account["full_name"], "")
                self.assertIsNone(account["email"])

    def test_cli_cannot_create_an_additional_admin(self):
        result = self.app.test_cli_runner().invoke(
            args=["create-user", "--username", "another-admin", "--role", "admin"]
        )
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("admin-only Team access page", result.output)

    def test_cashier_cannot_manage_team_accounts(self):
        self.login("cashier", "cashier-pass")
        self.assertEqual(self.client.get("/team/").status_code, 403)

    def test_admin_can_create_and_promote_admin_accounts(self):
        self.login()
        page = self.client.get("/team/")
        self.assertEqual(page.status_code, 200)
        token = re.search(
            rb'name="csrf_token" value="([^"]+)"', page.data
        ).group(1).decode()
        created = self.client.post(
            "/team/create",
            data={
                "full_name": "New Manager",
                "username": "manager",
                "email": "manager@example.com",
                "password": "ManagerPass123",
                "confirm_password": "ManagerPass123",
                "role": "admin",
                "csrf_token": token,
            },
            follow_redirects=True,
        )
        self.assertIn(b"Admin account created", created.data)
        promoted = self.client.post(
            f"/team/{self.cashier_id}/promote",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn(b"Account promoted to admin", promoted.data)
        with self.app.app_context():
            roles = get_db().execute(
                "SELECT username, role FROM users WHERE username IN ('manager', 'cashier')"
            ).fetchall()
            self.assertEqual({row["role"] for row in roles}, {"admin"})

    def test_login_rejects_invalid_password(self):
        response = self.post_with_csrf(
            "/login",
            data={"username": "admin", "password": "wrong"},
            follow_redirects=True,
        )
        self.assertIn(b"not recognized", response.data)

    def test_valid_login_sets_session_and_opens_admin_dashboard(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Store overview", response.data)
        with self.client.session_transaction() as session:
            self.assertEqual(session["user_id"], self.admin_id)

    def test_unauthenticated_user_is_redirected(self):
        response = self.client.get("/products/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.location)

    def test_cashier_can_bill_but_cannot_open_admin_pages(self):
        self.login("cashier", "cashier-pass")
        dashboard = self.client.get("/")
        self.assertEqual(dashboard.status_code, 302)
        self.assertIn("/billing/", dashboard.location)
        self.assertEqual(self.client.get("/products/").status_code, 403)
        self.assertEqual(self.client.get("/reports/").status_code, 403)
        self.assertEqual(self.client.get("/billing/").status_code, 200)

    def test_admin_can_create_product(self):
        self.login()
        response = self.post_with_csrf(
            "/products/new",
            data={
                "name": "Fresh Pears",
                "category": "Produce",
                "unit_price": "18.25",
                "stock_qty": "12",
                "reorder_level": "4",
                "expiry_date": "",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Fresh Pears", response.data)
        with self.app.app_context():
            saved = get_db().execute(
                "SELECT unit_price, stock_qty FROM products WHERE name = ?",
                ("Fresh Pears",),
            ).fetchone()
            self.assertEqual(saved["stock_qty"], 12)
            self.assertEqual(float(saved["unit_price"]), 18.25)

    def test_admin_can_edit_product_fields(self):
        self.login()
        expiry = (date.today() + timedelta(days=45)).isoformat()
        response = self.post_with_csrf(
            f"/products/{self.product_id}/edit",
            data={
                "name": "Updated Green Apples",
                "category": "Fresh Produce",
                "unit_price": "12.75",
                "stock_qty": "18",
                "reorder_level": "6",
                "expiry_date": expiry,
            },
            follow_redirects=True,
        )
        self.assertIn(b"Product updated", response.data)
        with self.app.app_context():
            saved = get_db().execute(
                """
                SELECT name, category, unit_price, stock_qty, reorder_level, expiry_date
                FROM products WHERE product_id = ?
                """,
                (self.product_id,),
            ).fetchone()
            self.assertEqual(
                tuple(saved),
                ("Updated Green Apples", "Fresh Produce", 12.75, 18, 6, expiry),
            )

    def test_product_search_and_status_and_stock_filters(self):
        with self.app.app_context():
            active_id = self.add_product("Filter Pears", "Produce", "8", 2, 5)
            archived_id = self.add_product("Archived Pears", "Produce", "9", 8, 2)
            db = get_db()
            db.execute(
                "UPDATE products SET is_active = 0 WHERE product_id = ?",
                (archived_id,),
            )
            db.commit()
        self.login()

        active_low = self.client.get(
            "/products/?q=pear&status=active&stock=low"
        )
        self.assertIn(b"Filter Pears", active_low.data)
        self.assertNotIn(b"Archived Pears", active_low.data)

        archived = self.client.get("/products/?q=pear&status=archived")
        self.assertIn(b"Archived Pears", archived.data)
        self.assertNotIn(b"Filter Pears", archived.data)

        category_match = self.client.get("/products/?q=Produce&status=all")
        self.assertIn(b"Filter Pears", category_match.data)
        self.assertIn(b"Archived Pears", category_match.data)
        self.assertGreater(active_id, 0)

    def test_product_validation_rejects_negative_stock(self):
        self.login()
        response = self.post_with_csrf(
            "/products/new",
            data={
                "name": "Bad Stock",
                "category": "Produce",
                "unit_price": "10",
                "stock_qty": "-1",
                "reorder_level": "0",
                "expiry_date": "",
            },
            follow_redirects=True,
        )
        self.assertIn(b"cannot be negative", response.data)
        with self.app.app_context():
            count = get_db().execute(
                "SELECT COUNT(*) FROM products WHERE name = 'Bad Stock'"
            ).fetchone()[0]
            self.assertEqual(count, 0)

    def test_product_validation_rejects_invalid_expiry_date(self):
        self.login()
        response = self.post_with_csrf(
            "/products/new",
            data={
                "name": "Bad Expiry",
                "category": "Produce",
                "unit_price": "10",
                "stock_qty": "1",
                "reorder_level": "0",
                "expiry_date": "2026-02-31",
            },
            follow_redirects=True,
        )
        self.assertIn(b"valid expiry date", response.data)

    def test_archiving_preserves_historic_sale_items(self):
        with self.app.app_context():
            db = get_db()
            sale_id = db.execute(
                """
                INSERT INTO sales (sale_date, sale_time, user_id, discount_amount, total_amount)
                VALUES ('2026-01-01', '12:00:00', ?, 0, 10)
                """,
                (self.admin_id,),
            ).lastrowid
            db.execute(
                "INSERT INTO sale_items (sale_id, product_id, quantity, price) VALUES (?, ?, 1, 10)",
                (sale_id, self.product_id),
            )
            db.commit()
        self.login()
        response = self.post_with_csrf(
            f"/products/{self.product_id}/archive", follow_redirects=True
        )
        self.assertIn(b"Product archived", response.data)
        with self.app.app_context():
            product = get_db().execute(
                "SELECT is_active FROM products WHERE product_id = ?",
                (self.product_id,),
            ).fetchone()
            item_count = get_db().execute(
                "SELECT COUNT(*) FROM sale_items WHERE sale_id = ?", (sale_id,)
            ).fetchone()[0]
            self.assertEqual(product["is_active"], 0)
            self.assertEqual(item_count, 1)

    def test_archived_product_can_be_restored(self):
        self.login()
        archived = self.post_with_csrf(
            f"/products/{self.product_id}/archive", follow_redirects=True
        )
        self.assertIn(b"Product archived", archived.data)
        restored = self.post_with_csrf(
            f"/products/{self.product_id}/restore", follow_redirects=True
        )
        self.assertIn(b"Product restored", restored.data)
        with self.app.app_context():
            active = get_db().execute(
                "SELECT is_active FROM products WHERE product_id = ?",
                (self.product_id,),
            ).fetchone()["is_active"]
            self.assertEqual(active, 1)

    def test_bill_discount_and_stock_are_saved_atomically(self):
        self.login()
        response = self.post_with_csrf(
            "/billing/",
            data={
                "product_id": [str(self.product_id)],
                "quantity": ["2"],
                "discount_percent": "10",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Total payable", response.data)
        self.assertIn("₹".encode(), response.data)
        with self.app.app_context():
            db = get_db()
            sale = db.execute(
                "SELECT discount_amount, total_amount FROM sales ORDER BY sale_id DESC LIMIT 1"
            ).fetchone()
            product = db.execute(
                "SELECT stock_qty FROM products WHERE product_id = ?", (self.product_id,)
            ).fetchone()
            self.assertEqual(float(sale["discount_amount"]), 2.0)
            self.assertEqual(float(sale["total_amount"]), 18.0)
            self.assertEqual(product["stock_qty"], 18)

    def test_bill_can_contain_multiple_products(self):
        with self.app.app_context():
            pear_id = self.add_product("Green Pears", "Produce", "5.00", 8, 2)
            get_db().commit()
        self.login()
        response = self.post_with_csrf(
            "/billing/",
            data={
                "product_id": [str(self.product_id), str(pear_id)],
                "quantity": ["2", "3"],
                "discount_percent": "0",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sale_items").fetchone()[0], 2)
            self.assertEqual(
                db.execute(
                    "SELECT stock_qty FROM products WHERE product_id = ?", (pear_id,)
                ).fetchone()[0],
                5,
            )

    def test_one_hundred_percent_discount_is_valid(self):
        self.login()
        response = self.post_with_csrf(
            "/billing/",
            data={
                "product_id": [str(self.product_id)],
                "quantity": ["1"],
                "discount_percent": "100",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            sale = get_db().execute(
                "SELECT discount_amount, total_amount FROM sales ORDER BY sale_id DESC LIMIT 1"
            ).fetchone()
            self.assertEqual(float(sale["discount_amount"]), 10.0)
            self.assertEqual(float(sale["total_amount"]), 0.0)

    def test_bill_rejects_quantity_above_stock_without_partial_sale(self):
        self.login()
        response = self.post_with_csrf(
            "/billing/",
            data={
                "product_id": [str(self.product_id)],
                "quantity": ["21"],
                "discount_percent": "0",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Not enough stock", response.data)
        with self.app.app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sales").fetchone()[0], 0)
            self.assertEqual(
                db.execute(
                    "SELECT stock_qty FROM products WHERE product_id = ?",
                    (self.product_id,),
                ).fetchone()[0],
                20,
            )

    def test_bill_with_later_unavailable_item_does_not_deduct_earlier_item(self):
        with self.app.app_context():
            low_stock_id = self.add_product("Limited Peaches", "Produce", "7", 1, 0)
            get_db().commit()
        self.login()
        response = self.post_with_csrf(
            "/billing/",
            data={
                "product_id": [str(self.product_id), str(low_stock_id)],
                "quantity": ["2", "2"],
                "discount_percent": "0",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Not enough stock", response.data)
        with self.app.app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sales").fetchone()[0], 0)
            self.assertEqual(
                db.execute(
                    "SELECT stock_qty FROM products WHERE product_id = ?",
                    (self.product_id,),
                ).fetchone()[0],
                20,
            )

    def test_bill_rejects_negative_quantity(self):
        self.login()
        response = self.post_with_csrf(
            "/billing/",
            data={
                "product_id": [str(self.product_id)],
                "quantity": ["-2"],
                "discount_percent": "0",
            },
            follow_redirects=True,
        )
        self.assertIn(b"positive whole numbers", response.data)

    def test_bill_rejects_discount_over_one_hundred_percent(self):
        self.login()
        response = self.post_with_csrf(
            "/billing/",
            data={
                "product_id": [str(self.product_id)],
                "quantity": ["1"],
                "discount_percent": "100.01",
            },
            follow_redirects=True,
        )
        self.assertIn(b"between 0% and 100%", response.data)

    def test_bill_pdf_download_and_printable_receipt(self):
        self.login()
        receipt = self.post_with_csrf(
            "/billing/",
            data={
                "product_id": [str(self.product_id)],
                "quantity": ["1"],
                "discount_percent": "0",
            },
        )
        pdf_url = receipt.location.replace("/receipt", "/pdf")
        pdf = self.client.get(pdf_url)
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.mimetype, "application/pdf")
        self.assertTrue(pdf.data.startswith(b"%PDF"))
        printable = self.client.get(receipt.location)
        self.assertIn(b"window.print()", printable.data)

    def test_csv_import_reports_valid_rows_and_skips_invalid_rows(self):
        self.login()
        content = (
            "name,category,unit_price,stock_qty,reorder_level,expiry_date\n"
            "Mangoes,Produce,30.50,10,2,\n"
            "Bad Item,Produce,20,-1,2,\n"
        )
        response = self.post_with_csrf(
            "/products/import",
            data={"file": (io.BytesIO(content.encode()), "products.csv")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"Imported 1 product", response.data)
        self.assertIn(b"Row 3", response.data)
        with self.app.app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT COUNT(*) FROM products").fetchone()[0], 2)

    def test_reports_show_four_kpis_and_stock_turnover_is_deferred(self):
        with self.app.app_context():
            db = get_db()
            db.execute(
                """
                INSERT INTO sales (sale_date, sale_time, user_id, discount_amount, total_amount)
                VALUES ('2026-12-01', '10:00:00', ?, 0, 20)
                """,
                (self.admin_id,),
            )
            db.commit()
        self.login()
        response = self.client.get("/reports/?start=2026-12-01&end=2026-12-31")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Total revenue", response.data)
        self.assertIn(b"Average bill value", response.data)
        self.assertIn(b"Stock turnover", response.data)

    def test_reports_include_low_stock_and_near_expiry_products(self):
        expiry = (date.today() + timedelta(days=3)).isoformat()
        with self.app.app_context():
            self.add_product("Low Expiry Beans", "Pantry", "4", 1, 5, expiry)
            get_db().commit()
        self.login()
        today = date.today().isoformat()
        response = self.client.get(f"/reports/?start={today}&end={today}")
        self.assertIn(b"Low Expiry Beans", response.data)
        self.assertIn(b"Low-stock report", response.data)
        self.assertIn(b"Expiry report", response.data)

    def test_reports_chart_switches_between_revenue_and_quantity(self):
        with self.app.app_context():
            self.add_sale(
                "2026-12-01",
                "30.00",
                [(self.product_id, 3, "10.00")],
            )
            get_db().commit()
        self.login()
        with patch(
            "app.routes.reports.create_chart", wraps=create_chart
        ) as chart_spy:
            revenue_response = self.client.get(
                "/reports/?start=2026-12-01&end=2026-12-31&metric=revenue"
            )
            quantity_response = self.client.get(
                "/reports/?start=2026-12-01&end=2026-12-31&metric=quantity"
            )

        self.assertEqual(revenue_response.status_code, 200)
        self.assertEqual(quantity_response.status_code, 200)
        self.assertEqual(
            [call.args[1] for call in chart_spy.call_args_list],
            ["revenue", "quantity"],
        )
        chart_sources = re.findall(
            rb'<img class="img-fluid report-chart" src="data:image/svg\+xml;base64,([^"]+)"',
            revenue_response.data,
        ) + re.findall(
            rb'<img class="img-fluid report-chart" src="data:image/svg\+xml;base64,([^"]+)"',
            quantity_response.data,
        )
        self.assertEqual(len(chart_sources), 2)
        self.assertNotEqual(chart_sources[0], chart_sources[1])

    def test_daily_report_totals_and_bill_counts(self):
        with self.app.app_context():
            self.add_sale("2026-01-10", "10.00")
            self.add_sale("2026-01-10", "20.00")
            self.add_sale("2026-01-11", "7.00")
            self.add_sale("2026-01-12", "99.00")
            db = get_db()
            db.commit()
            report = build_report_data(db, "2026-01-10", "2026-01-11")

        daily = report["daily"].to_dict("records")
        self.assertEqual(
            [(row["sale_date"], row["revenue"], row["bills"]) for row in daily],
            [("2026-01-10", 30.0, 2), ("2026-01-11", 7.0, 1)],
        )
        self.assertEqual(report["total_revenue"], 37.0)
        self.assertEqual(report["bill_count"], 3)

    def test_monthly_report_totals_and_bill_counts(self):
        with self.app.app_context():
            self.add_sale("2026-01-05", "10.00")
            self.add_sale("2026-01-20", "20.00")
            self.add_sale("2026-02-02", "7.00")
            self.add_sale("2026-02-20", "13.00")
            self.add_sale("2026-03-01", "99.00")
            db = get_db()
            db.commit()
            report = build_report_data(db, "2026-01-01", "2026-02-28")

        monthly = report["monthly"].to_dict("records")
        self.assertEqual(
            [(row["month"], row["revenue"], row["bills"]) for row in monthly],
            [("2026-01", 30.0, 2), ("2026-02", 20.0, 2)],
        )

    def test_top_ten_products_are_ranked_by_units_sold(self):
        with self.app.app_context():
            for rank in range(1, 12):
                product_id = self.add_product(
                    f"Ranked Product {rank:02d}", "Produce", "2.00", 50, 1
                )
                quantity = rank
                self.add_sale(
                    "2026-12-01",
                    f"{2 * quantity:.2f}",
                    [(product_id, quantity, "2.00")],
                )
            db = get_db()
            db.commit()
            report = build_report_data(db, "2026-12-01", "2026-12-31")

        ranked = report["products"].to_dict("records")
        self.assertEqual(len(ranked), 10)
        self.assertEqual(ranked[0]["name"], "Ranked Product 11")
        self.assertEqual(ranked[0]["quantity"], 11)
        self.assertEqual(ranked[-1]["name"], "Ranked Product 02")
        self.assertNotIn("Ranked Product 01", [product["name"] for product in ranked])

    def test_category_share_and_report_kpis_are_calculated_correctly(self):
        with self.app.app_context():
            produce_id = self.add_product("KPI Apples", "Produce", "10.00", 20, 5)
            dairy_id = self.add_product("KPI Milk", "Dairy", "5.00", 20, 5)
            self.add_product("KPI Low Stock", "Pantry", "4.00", 1, 4)
            self.add_sale(
                "2026-01-10",
                "27.00",
                [(produce_id, 2, "10.00"), (dairy_id, 2, "5.00")],
                discount_amount="3.00",
            )
            self.add_sale(
                "2026-01-11",
                "10.00",
                [(produce_id, 1, "10.00")],
            )
            db = get_db()
            db.commit()
            report = build_report_data(db, "2026-01-01", "2026-01-31")

        categories = {
            row["category"]: row
            for row in report["categories"].to_dict("records")
        }
        self.assertAlmostEqual(categories["Produce"]["revenue"], 28.0)
        self.assertAlmostEqual(categories["Dairy"]["revenue"], 9.0)
        self.assertAlmostEqual(categories["Produce"]["share"], 28 / 37 * 100)
        self.assertAlmostEqual(report["total_revenue"], 37.0)
        self.assertEqual(report["bill_count"], 2)
        self.assertAlmostEqual(report["average_bill"], 18.5)
        self.assertEqual(report["low_stock_count"], 1)
        self.assertAlmostEqual(report["top_category_share"], 28 / 37 * 100)

    def test_slow_mover_ranking_uses_trailing_thirty_day_window(self):
        with self.app.app_context():
            self.add_sale(
                "2026-02-28",
                "20.00",
                [(self.product_id, 20, "1.00")],
            )
            for quantity in range(11):
                product_id = self.add_product(
                    f"Slow Product {quantity:02d}", "Pantry", "1.00", 50, 1
                )
                if quantity == 0:
                    self.add_sale(
                        "2026-01-29",
                        "9.00",
                        [(product_id, 9, "1.00")],
                    )
                elif quantity > 0:
                    self.add_sale(
                        "2026-02-28",
                        f"{quantity:.2f}",
                        [(product_id, quantity, "1.00")],
                    )
            db = get_db()
            db.commit()
            report = build_report_data(db, "2026-01-01", "2026-02-28")

        slow_movers = report["slow_movers"]
        self.assertEqual(
            [product["name"] for product in slow_movers],
            [f"Slow Product {quantity:02d}" for quantity in range(10)],
        )
        self.assertEqual(
            [product["quantity_30_days"] for product in slow_movers],
            list(range(10)),
        )

    def test_slow_mover_pandas_ranking_matches_legacy_behavior(self):
        with self.app.app_context():
            db = get_db()
            db.execute(
                "UPDATE products SET is_active = 0 WHERE product_id = ?",
                (self.product_id,),
            )

            products = {}
            for name in (
                "Never Sold",
                "Outside Before",
                "Outside After",
                "Zero Sales",
                "Boundary Start",
                "Boundary End",
                "Twin",
                "Twin",
                "Cutoff A",
                "Cutoff B",
                "Cutoff C",
                "Cutoff D",
                "Beyond Cutoff",
                "Archived Product",
            ):
                product_id = self.add_product(name, "Test", "1.00", 50, 0)
                products.setdefault(name, []).append(product_id)

            self.add_sale(
                "2026-01-29",
                "5.00",
                [(products["Outside Before"][0], 5, "1.00")],
            )
            self.add_sale(
                "2026-03-01",
                "6.00",
                [(products["Outside After"][0], 6, "1.00")],
            )
            self.add_sale(
                "2026-01-30",
                "1.00",
                [(products["Boundary Start"][0], 1, "1.00")],
            )
            self.add_sale(
                "2026-02-28",
                "1.00",
                [(products["Boundary End"][0], 1, "1.00")],
            )
            for product_id in products["Twin"]:
                self.add_sale("2026-02-10", "2.00", [(product_id, 2, "1.00")])
            for name in ("Cutoff A", "Cutoff B", "Cutoff C", "Cutoff D"):
                self.add_sale(
                    "2026-02-10",
                    "3.00",
                    [(products[name][0], 3, "1.00")],
                )
            self.add_sale(
                "2026-02-10",
                "4.00",
                [(products["Beyond Cutoff"][0], 4, "1.00")],
            )
            archived_id = products["Archived Product"][0]
            self.add_sale("2026-01-30", "1.00", [(archived_id, 1, "1.00")])
            db.execute(
                "UPDATE products SET is_active = 0 WHERE product_id = ?",
                (archived_id,),
            )
            db.commit()

            report = build_report_data(db, "2026-01-01", "2026-02-28")

            legacy_recent_rows = db.execute(
                """
                SELECT si.product_id, SUM(si.quantity) AS quantity
                FROM sale_items AS si
                JOIN sales AS s ON s.sale_id = si.sale_id
                WHERE s.sale_date BETWEEN ? AND ?
                GROUP BY si.product_id
                """,
                ("2026-01-30", "2026-02-28"),
            ).fetchall()
            legacy_quantities = {
                row["product_id"]: row["quantity"] for row in legacy_recent_rows
            }
            legacy_products = db.execute(
                "SELECT product_id, name, category, stock_qty FROM products "
                "WHERE is_active = 1 ORDER BY name"
            ).fetchall()
            expected = [
                {
                    "product_id": product["product_id"],
                    "name": product["name"],
                    "category": product["category"],
                    "stock_qty": product["stock_qty"],
                    "quantity_30_days": legacy_quantities.get(
                        product["product_id"], 0
                    ),
                }
                for product in legacy_products
            ]
            expected.sort(
                key=lambda product: (
                    product["quantity_30_days"],
                    product["name"],
                )
            )
            expected = expected[:10]

        slow_movers = report["slow_movers"]
        self.assertEqual(slow_movers, expected)
        self.assertEqual(
            [product["name"] for product in slow_movers],
            [
                "Never Sold",
                "Outside After",
                "Outside Before",
                "Zero Sales",
                "Boundary End",
                "Boundary Start",
                "Twin",
                "Twin",
                "Cutoff A",
                "Cutoff B",
            ],
        )
        self.assertEqual(
            [tuple(product) for product in slow_movers],
            [
                (
                    "product_id",
                    "name",
                    "category",
                    "stock_qty",
                    "quantity_30_days",
                )
            ]
            * 10,
        )
        self.assertTrue(
            all(type(product["quantity_30_days"]) is int for product in slow_movers)
        )
        self.assertEqual(
            [product["quantity_30_days"] for product in slow_movers],
            [0, 0, 0, 0, 1, 1, 2, 2, 3, 3],
        )
        self.assertNotIn(archived_id, [product["product_id"] for product in slow_movers])
        self.assertNotIn("Cutoff C", [product["name"] for product in slow_movers])
        self.assertNotIn("Cutoff D", [product["name"] for product in slow_movers])
        self.assertNotIn("Beyond Cutoff", [product["name"] for product in slow_movers])

    def test_slow_movers_are_empty_when_no_products_are_active(self):
        with self.app.app_context():
            db = get_db()
            db.execute("UPDATE products SET is_active = 0")
            db.commit()
            report = build_report_data(db, "2026-01-01", "2026-01-31")

        self.assertEqual(report["slow_movers"], [])

    def test_expiry_report_includes_today_and_exactly_fifteen_days(self):
        with self.app.app_context():
            database_today = get_db().execute("SELECT date('now')").fetchone()[0]
            today = date.fromisoformat(database_today)
            for name, days in (
                ("Expired Yesterday", -1),
                ("Expires Today", 0),
                ("Expires in 15 Days", 15),
                ("Expires in 16 Days", 16),
            ):
                self.add_product(
                    name,
                    "Produce",
                    "1.00",
                    5,
                    1,
                    (today + timedelta(days=days)).isoformat(),
                )
            get_db().commit()
        self.login()

        response = self.client.get(
            f"/reports/?start={database_today}&end={database_today}"
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            report = build_report_data(
                get_db(), database_today, database_today
            )
        expiring_names = {product["name"] for product in report["expiring"]}
        self.assertEqual(expiring_names, {"Expires Today", "Expires in 15 Days"})
        self.assertIn(b"Expiry report", response.data)

    def test_sample_data_generator_creates_required_counts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app = create_app(
                {
                    "TESTING": True,
                    "SECRET_KEY": "seed-test",
                    "DATABASE": str(Path(temp_dir) / "seed.sqlite"),
                }
            )
            with app.app_context():
                init_db()
                db = get_db()
                db.execute(
                    "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                    ("seed-admin", generate_password_hash("password"), "admin"),
                )
                db.commit()
                with db:
                    products, sales = create_sample_data(
                        db, random.Random(12), today=date(2026, 12, 7)
                    )
                self.assertGreaterEqual(products, 50)
                self.assertGreaterEqual(sales, 500)
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM sales").fetchone()[0],
                    sales,
                )
                sale_span = db.execute(
                    """
                    SELECT MIN(sale_date) AS first_sale, MAX(sale_date) AS last_sale,
                           COUNT(DISTINCT strftime('%Y-%m', sale_date)) AS months
                    FROM sales
                    """
                ).fetchone()
                self.assertGreaterEqual(
                    sale_span["first_sale"],
                    (date(2026, 12, 7) - timedelta(days=179)).isoformat(),
                )
                self.assertLessEqual(sale_span["last_sale"], "2026-12-07")
                self.assertLessEqual(
                    sale_span["first_sale"],
                    (date(2026, 12, 7) - timedelta(days=150)).isoformat(),
                )
                self.assertGreaterEqual(
                    sale_span["last_sale"],
                    (date(2026, 12, 7) - timedelta(days=29)).isoformat(),
                )
                self.assertGreaterEqual(sale_span["months"], 5)

    def test_reports_export_csv(self):
        with self.app.app_context():
            db = get_db()
            db.execute(
                """
                INSERT INTO sales (sale_date, sale_time, user_id, discount_amount, total_amount)
                VALUES ('2026-12-01', '10:00:00', ?, 0, 20)
                """,
                (self.admin_id,),
            )
            db.commit()
        self.login()
        response = self.client.get(
            "/reports/export.csv?start=2026-12-01&end=2026-12-31"
        )
        self.assertEqual(response.mimetype, "text/csv")
        rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
        self.assertEqual(rows[0][0], "sale_id")
        self.assertEqual(rows[1][4], "20.00")

    def test_invalid_report_range_is_rejected(self):
        self.login()
        response = self.client.get(
            "/reports/?start=2026-12-31&end=2026-12-01",
            follow_redirects=True,
        )
        self.assertIn(b"start date must be on or before", response.data)


if __name__ == "__main__":
    unittest.main()
