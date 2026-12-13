import unittest
from contextlib import contextmanager
from unittest.mock import patch

import app as storefront


class FakeConnection:
    def start_transaction(self):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass


class FakeCursor:
    lastrowid = 23

    def __init__(self, inserted_items):
        self.inserted_items = inserted_items
        self.one = None
        self.many = []

    def execute(self, query, parameters=()):
        query = " ".join(query.split())
        self.one = None
        self.many = []
        if query.startswith("SELECT stock, COALESCE(is_active"):
            self.one = {"stock": 10, "is_active": True}
        elif query.startswith("SELECT color_name, color_code"):
            self.many = [{"color_name": "Navy", "color_code": "#000080"}]
        elif query.startswith("SELECT size_label"):
            self.many = [{"size_label": "42"}]
        elif query.startswith("SELECT id AS cart_id FROM cart"):
            self.one = {"cart_id": 23}
        elif query.startswith("SELECT id, quantity FROM cart_items"):
            self.one = None
        elif query.startswith("SELECT COALESCE(SUM(quantity), 0)"):
            self.one = {"quantity": 0}
        elif query.startswith("INSERT INTO cart_items"):
            self.inserted_items.append(parameters)

    def fetchone(self):
        return self.one

    def fetchall(self):
        return self.many

    def close(self):
        pass


class CartAuthenticationFlowTests(unittest.TestCase):
    def setUp(self):
        self.previous_testing = storefront.app.config.get("TESTING")
        self.previous_csrf = storefront.app.config.get("WTF_CSRF_ENABLED")
        storefront.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
        self.inserted_items = []

    def tearDown(self):
        storefront.app.config["TESTING"] = self.previous_testing
        storefront.app.config["WTF_CSRF_ENABLED"] = self.previous_csrf

    def test_registration_finishes_guest_cart_add_with_selected_options(self):
        @contextmanager
        def fake_database_cursor():
            yield FakeConnection(), FakeCursor(self.inserted_items)

        with patch.object(storefront, "database_cursor", fake_database_cursor):
            with storefront.app.test_client() as client:
                response = client.post(
                    "/cart/add/17",
                    data={"quantity": "2", "color": "Navy", "size": "42"},
                )
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.location.endswith("/login"))
                with client.session_transaction() as session:
                    self.assertEqual(
                        session["pending_cart_item"],
                        {
                            "product_id": 17,
                            "quantity": "2",
                            "color": "Navy",
                            "size": "42",
                        },
                    )

                response = client.post(
                    "/register",
                    data={
                        "full_name": "New Customer",
                        "email": "new@example.com",
                        "password": "secure-password",
                    },
                )
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.location.endswith("/cart/add/17"))

                response = client.get(response.location)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.location.endswith("/cart"))
                self.assertEqual(
                    self.inserted_items,
                    [(23, 17, 2, "Navy", "#000080", "42")],
                )
                with client.session_transaction() as session:
                    self.assertNotIn("pending_cart_item", session)

    def test_login_preserves_pending_cart_action(self):
        with storefront.app.test_client() as client:
            with client.session_transaction() as session:
                session["pending_cart_item"] = {
                    "product_id": 17,
                    "quantity": "1",
                    "color": "",
                    "size": "",
                }

            with patch.object(
                storefront,
                "_authenticate",
                return_value={
                    "user_id": 23,
                    "role": "customer",
                    "full_name": "Existing Customer",
                },
            ):
                response = client.post(
                    "/login",
                    data={"email": "existing@example.com", "password": "password"},
                )

            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.location.endswith("/cart/add/17"))
            with client.session_transaction() as session:
                self.assertEqual(session["role"], "customer")
                self.assertEqual(
                    session["pending_cart_item"]["product_id"],
                    17,
                )


if __name__ == "__main__":
    unittest.main()
