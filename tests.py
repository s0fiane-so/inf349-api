import pytest
import json
from unittest.mock import patch, MagicMock
from io import BytesIO

import os
os.environ["FLASK_APP"] = "inf349"

from inf349 import create_app, calculate_shipping
from models import db, Product, Order, init_db_tables


@pytest.fixture
def app():
    """Create app with in-memory test database."""
    with patch("inf349.fetch_and_store_products"):
        with patch("inf349.init_db_tables"):
            import inf349 as app_module
            flask_app = app_module.app
            flask_app.config["TESTING"] = True

    db.init(":memory:")
    init_db_tables()

    Product.create(
        id=1,
        name="Brown eggs",
        description="Raw organic brown eggs in a basket",
        price=28.1,
        weight=400,
        in_stock=True,
        image="0.jpg",
    )
    Product.create(
        id=2,
        name="Sweet fresh strawberry",
        description="Sweet fresh strawberry on the wooden table",
        price=29.45,
        weight=299,
        in_stock=True,
        image="1.jpg",
    )
    Product.create(
        id=3,
        name="Out of stock item",
        description="Not available",
        price=10.0,
        weight=100,
        in_stock=False,
        image="3.jpg",
    )

    yield flask_app

    db.close()


@pytest.fixture
def client(app):
    return app.test_client()


def make_urlopen_mock(response_data, status=200):
    """Helper to create a mock for urllib.request.urlopen."""
    mock_response = MagicMock()
    mock_response.read.return_value = json.dumps(response_data).encode("utf-8")
    mock_response.__enter__ = lambda s: s
    mock_response.__exit__ = MagicMock(return_value=False)
    return mock_response


# ─── Unit Tests ───────────────────────────────────────────────────────────────

class TestCalculateShipping:
    def test_under_500g(self):
        assert calculate_shipping(400) == 5.0

    def test_exactly_500g(self):
        assert calculate_shipping(500) == 10.0

    def test_between_500g_and_2kg(self):
        assert calculate_shipping(1000) == 10.0

    def test_exactly_2000g(self):
        assert calculate_shipping(2000) == 25.0

    def test_over_2kg(self):
        assert calculate_shipping(3000) == 25.0

    def test_just_below_500g(self):
        assert calculate_shipping(499) == 5.0


# ─── Functional Tests ─────────────────────────────────────────────────────────

class TestGetProducts:
    def test_returns_product_list(self, client):
        resp = client.get("/")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "products" in data
        assert len(data["products"]) >= 2

    def test_product_fields(self, client):
        resp = client.get("/")
        product = resp.get_json()["products"][0]
        for field in ["id", "name", "description", "price", "weight", "in_stock", "image"]:
            assert field in product


class TestCreateOrder:
    def test_missing_product_field(self, client):
        resp = client.post("/order", json={})
        assert resp.status_code == 422
        data = resp.get_json()
        assert data["errors"]["product"]["code"] == "missing-fields"

    def test_missing_quantity(self, client):
        resp = client.post("/order", json={"product": {"id": 1}})
        assert resp.status_code == 422

    def test_missing_id(self, client):
        resp = client.post("/order", json={"product": {"quantity": 1}})
        assert resp.status_code == 422

    def test_quantity_zero(self, client):
        resp = client.post("/order", json={"product": {"id": 1, "quantity": 0}})
        assert resp.status_code == 422

    def test_quantity_negative(self, client):
        resp = client.post("/order", json={"product": {"id": 1, "quantity": -1}})
        assert resp.status_code == 422

    def test_out_of_stock(self, client):
        resp = client.post("/order", json={"product": {"id": 3, "quantity": 1}})
        assert resp.status_code == 422
        data = resp.get_json()
        assert data["errors"]["product"]["code"] == "out-of-inventory"

    def test_product_not_found(self, client):
        resp = client.post("/order", json={"product": {"id": 9999, "quantity": 1}})
        assert resp.status_code == 422
        data = resp.get_json()
        assert data["errors"]["product"]["code"] == "out-of-inventory"

    def test_valid_order_redirects(self, client):
        resp = client.post(
            "/order",
            json={"product": {"id": 1, "quantity": 1}},
            follow_redirects=False,
        )
        assert resp.status_code == 302
        assert "/order/" in resp.headers["Location"]

    def test_valid_order_creates_order(self, client):
        resp = client.post(
            "/order",
            json={"product": {"id": 1, "quantity": 1}},
            follow_redirects=True,
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert "order" in data
        order = data["order"]
        assert order["product"]["id"] == 1
        assert order["product"]["quantity"] == 1
        assert order["paid"] is False
        assert order["email"] is None


class TestGetOrder:
    def _create_order(self, client, product_id=1, quantity=1):
        resp = client.post(
            "/order",
            json={"product": {"id": product_id, "quantity": quantity}},
            follow_redirects=True,
        )
        return resp.get_json()["order"]["id"]

    def test_get_existing_order(self, client):
        order_id = self._create_order(client)
        resp = client.get(f"/order/{order_id}")
        assert resp.status_code == 200

    def test_get_nonexistent_order(self, client):
        resp = client.get("/order/99999")
        assert resp.status_code == 404

    def test_order_fields_present(self, client):
        order_id = self._create_order(client)
        resp = client.get(f"/order/{order_id}")
        order = resp.get_json()["order"]
        for field in ["id", "product", "total_price", "total_price_tax", "email",
                      "shipping_information", "credit_card", "transaction", "paid", "shipping_price"]:
            assert field in order

    def test_shipping_price_under_500g(self, client):
        order_id = self._create_order(client, product_id=1, quantity=1)
        resp = client.get(f"/order/{order_id}")
        order = resp.get_json()["order"]
        assert order["shipping_price"] == 5.0

    def test_total_price_calculation(self, client):
        order_id = self._create_order(client, product_id=1, quantity=2)
        resp = client.get(f"/order/{order_id}")
        order = resp.get_json()["order"]
        assert round(order["total_price"], 2) == round(28.1 * 2, 2)


class TestUpdateOrderShipping:
    def _create_order(self, client):
        resp = client.post(
            "/order",
            json={"product": {"id": 1, "quantity": 1}},
            follow_redirects=True,
        )
        return resp.get_json()["order"]["id"]

    def _shipping_payload(self, province="QC"):
        return {
            "order": {
                "email": "test@example.com",
                "shipping_information": {
                    "country": "Canada",
                    "address": "201, rue President-Kennedy",
                    "postal_code": "G7X 3Y7",
                    "city": "Chicoutimi",
                    "province": province,
                },
            }
        }

    def test_put_shipping_info(self, client):
        order_id = self._create_order(client)
        resp = client.put(f"/order/{order_id}", json=self._shipping_payload())
        assert resp.status_code == 200
        order = resp.get_json()["order"]
        assert order["email"] == "test@example.com"
        assert order["shipping_information"]["province"] == "QC"

    def test_missing_email(self, client):
        order_id = self._create_order(client)
        payload = {
            "order": {
                "shipping_information": {
                    "country": "Canada",
                    "address": "123 Rue",
                    "postal_code": "H1H 1H1",
                    "city": "Montreal",
                    "province": "QC",
                }
            }
        }
        resp = client.put(f"/order/{order_id}", json=payload)
        assert resp.status_code == 422
        assert resp.get_json()["errors"]["order"]["code"] == "missing-fields"

    def test_missing_shipping_field(self, client):
        order_id = self._create_order(client)
        payload = {
            "order": {
                "email": "test@example.com",
                "shipping_information": {
                    "country": "Canada",
                    "province": "QC",
                },
            }
        }
        resp = client.put(f"/order/{order_id}", json=payload)
        assert resp.status_code == 422

    def test_nonexistent_order(self, client):
        resp = client.put("/order/99999", json=self._shipping_payload())
        assert resp.status_code == 404

    def test_tax_qc(self, client):
        order_id = self._create_order(client)
        client.put(f"/order/{order_id}", json=self._shipping_payload("QC"))
        resp = client.get(f"/order/{order_id}")
        order = resp.get_json()["order"]
        expected = round(order["total_price"] * 1.15, 2)
        assert round(order["total_price_tax"], 2) == expected

    def test_tax_on(self, client):
        order_id = self._create_order(client)
        client.put(f"/order/{order_id}", json=self._shipping_payload("ON"))
        resp = client.get(f"/order/{order_id}")
        order = resp.get_json()["order"]
        expected = round(order["total_price"] * 1.13, 2)
        assert round(order["total_price_tax"], 2) == expected

    def test_tax_ab(self, client):
        order_id = self._create_order(client)
        client.put(f"/order/{order_id}", json=self._shipping_payload("AB"))
        resp = client.get(f"/order/{order_id}")
        order = resp.get_json()["order"]
        expected = round(order["total_price"] * 1.05, 2)
        assert round(order["total_price_tax"], 2) == expected


# ─── Integration Tests ────────────────────────────────────────────────────────

class TestPaymentIntegration:
    def _setup_order_with_shipping(self, client):
        resp = client.post(
            "/order",
            json={"product": {"id": 1, "quantity": 1}},
            follow_redirects=True,
        )
        order_id = resp.get_json()["order"]["id"]

        client.put(f"/order/{order_id}", json={
            "order": {
                "email": "test@example.com",
                "shipping_information": {
                    "country": "Canada",
                    "address": "201, rue President-Kennedy",
                    "postal_code": "G7X 3Y7",
                    "city": "Chicoutimi",
                    "province": "QC",
                },
            }
        })
        return order_id

    def test_pay_without_shipping_info(self, client):
        resp = client.post(
            "/order",
            json={"product": {"id": 1, "quantity": 1}},
            follow_redirects=True,
        )
        order_id = resp.get_json()["order"]["id"]

        resp = client.put(f"/order/{order_id}", json={
            "credit_card": {
                "name": "John Doe",
                "number": "4242 4242 4242 4242",
                "expiration_year": 2030,
                "cvv": "123",
                "expiration_month": 9,
            }
        })
        assert resp.status_code == 422
        assert resp.get_json()["errors"]["order"]["code"] == "missing-fields"

    @patch("urllib.request.urlopen")
    def test_successful_payment(self, mock_urlopen, client):
        mock_urlopen.return_value = make_urlopen_mock({
            "credit_card": {
                "name": "John Doe",
                "first_digits": "4242",
                "last_digits": "4242",
                "expiration_year": 2030,
                "expiration_month": 9,
            },
            "transaction": {
                "id": "abc123",
                "success": True,
                "amount_charged": 3865,
            },
        })

        order_id = self._setup_order_with_shipping(client)
        resp = client.put(f"/order/{order_id}", json={
            "credit_card": {
                "name": "John Doe",
                "number": "4242 4242 4242 4242",
                "expiration_year": 2030,
                "cvv": "123",
                "expiration_month": 9,
            }
        })
        assert resp.status_code == 200
        order = resp.get_json()["order"]
        assert order["paid"] is True
        assert order["credit_card"]["first_digits"] == "4242"
        assert order["transaction"]["id"] == "abc123"

    @patch("urllib.request.urlopen")
    def test_already_paid_order(self, mock_urlopen, client):
        mock_urlopen.return_value = make_urlopen_mock({
            "credit_card": {
                "name": "John Doe",
                "first_digits": "4242",
                "last_digits": "4242",
                "expiration_year": 2030,
                "expiration_month": 9,
            },
            "transaction": {
                "id": "abc123",
                "success": True,
                "amount_charged": 3865,
            },
        })

        order_id = self._setup_order_with_shipping(client)
        cc_payload = {
            "credit_card": {
                "name": "John Doe",
                "number": "4242 4242 4242 4242",
                "expiration_year": 2030,
                "cvv": "123",
                "expiration_month": 9,
            }
        }
        client.put(f"/order/{order_id}", json=cc_payload)

        resp = client.put(f"/order/{order_id}", json=cc_payload)
        assert resp.status_code == 422
        assert resp.get_json()["errors"]["order"]["code"] == "already-paid"

    @patch("urllib.request.urlopen")
    def test_card_declined(self, mock_urlopen, client):
        import urllib.error
        error_body = json.dumps({
            "errors": {
                "credit_card": {
                    "code": "card-declined",
                    "name": "La carte de credit a ete declinee",
                }
            }
        }).encode("utf-8")
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url=None, code=422, msg="Unprocessable Entity",
            hdrs=None, fp=BytesIO(error_body)
        )

        order_id = self._setup_order_with_shipping(client)
        resp = client.put(f"/order/{order_id}", json={
            "credit_card": {
                "name": "John Doe",
                "number": "4000 0000 0000 0002",
                "expiration_year": 2030,
                "cvv": "123",
                "expiration_month": 9,
            }
        })
        assert resp.status_code == 422
