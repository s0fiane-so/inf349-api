import click
import json
import urllib.request
import urllib.error
from flask import Flask, jsonify, request, redirect, url_for, abort

from models import db, Product, Order, init_db_tables

PRODUCTS_URL = "https://dimensweb.uqac.ca/~jgnault/shops/products/"
PAYMENT_URL = "https://dimensweb.uqac.ca/~jgnault/shops/pay/"

TAX_RATES = {
    "QC": 0.15,
    "ON": 0.13,
    "AB": 0.05,
    "BC": 0.12,
    "NS": 0.14,
}


def create_app():
    app = Flask(__name__)
    app.config["DATABASE"] = "orders.db"

    db.init(app.config["DATABASE"])

    @app.cli.command("init-db")
    def init_db_command():
        """Initialize the database and fetch products."""
        init_db_tables()
        fetch_and_store_products()
        click.echo("Database initialized.")

    @app.route("/", methods=["GET"])
    def get_products():
        products = list(Product.select().dicts())
        return jsonify({"products": products}), 200

    @app.route("/order", methods=["POST"])
    def create_order():
        data = request.get_json(silent=True) or {}

        product_data = data.get("product")
        if (
            not product_data
            or "id" not in product_data
            or "quantity" not in product_data
        ):
            return jsonify({
                "errors": {
                    "product": {
                        "code": "missing-fields",
                        "name": "La creation d'une commande necessite un produit"
                    }
                }
            }), 422

        quantity = product_data.get("quantity")
        if not isinstance(quantity, int) or quantity < 1:
            return jsonify({
                "errors": {
                    "product": {
                        "code": "missing-fields",
                        "name": "La creation d'une commande necessite un produit"
                    }
                }
            }), 422

        product_id = product_data.get("id")
        try:
            product = Product.get(Product.id == product_id)
        except Product.DoesNotExist:
            return jsonify({
                "errors": {
                    "product": {
                        "code": "out-of-inventory",
                        "name": "Le produit demande n'est pas en inventaire"
                    }
                }
            }), 422

        if not product.in_stock:
            return jsonify({
                "errors": {
                    "product": {
                        "code": "out-of-inventory",
                        "name": "Le produit demande n'est pas en inventaire"
                    }
                }
            }), 422

        total_price = round(product.price * quantity, 2)
        shipping_price = calculate_shipping(product.weight * quantity)

        order = Order.create(
            product_id=product_id,
            product_quantity=quantity,
            total_price=total_price,
            total_price_tax=None,
            shipping_price=shipping_price,
            email=None,
            paid=False,
            shipping_country=None,
            shipping_address=None,
            shipping_postal_code=None,
            shipping_city=None,
            shipping_province=None,
            cc_name=None,
            cc_first_digits=None,
            cc_last_digits=None,
            cc_expiration_year=None,
            cc_expiration_month=None,
            transaction_id=None,
            transaction_success=None,
            transaction_amount=None,
        )

        return redirect(url_for("get_order", order_id=order.id), code=302)

    @app.route("/order/<int:order_id>", methods=["GET"])
    def get_order(order_id):
        try:
            order = Order.get(Order.id == order_id)
        except Order.DoesNotExist:
            abort(404)

        return jsonify({"order": order_to_dict(order)}), 200

    @app.route("/order/<int:order_id>", methods=["PUT"])
    def update_order(order_id):
        try:
            order = Order.get(Order.id == order_id)
        except Order.DoesNotExist:
            abort(404)

        data = request.get_json(silent=True) or {}

        # Case 1: updating shipping info / email
        if "order" in data and "credit_card" not in data:
            order_data = data.get("order", {})

            email = order_data.get("email")
            shipping = order_data.get("shipping_information", {})

            missing = (
                not email
                or not shipping
                or not shipping.get("country")
                or not shipping.get("address")
                or not shipping.get("postal_code")
                or not shipping.get("city")
                or not shipping.get("province")
            )

            if missing:
                return jsonify({
                    "errors": {
                        "order": {
                            "code": "missing-fields",
                            "name": "Il manque un ou plusieurs champs qui sont obligatoires"
                        }
                    }
                }), 422

            province = shipping.get("province")
            tax_rate = TAX_RATES.get(province, 0)
            total_price_tax = round(order.total_price * (1 + tax_rate), 2)

            order.email = email
            order.shipping_country = shipping["country"]
            order.shipping_address = shipping["address"]
            order.shipping_postal_code = shipping["postal_code"]
            order.shipping_city = shipping["city"]
            order.shipping_province = province
            order.total_price_tax = total_price_tax
            order.save()

            return jsonify({"order": order_to_dict(order)}), 200

        # Case 2: paying with credit card
        elif "credit_card" in data and "order" not in data:
            if order.paid:
                return jsonify({
                    "errors": {
                        "order": {
                            "code": "already-paid",
                            "name": "La commande a deja ete payee."
                        }
                    }
                }), 422

            if not order.email or not order.shipping_address:
                return jsonify({
                    "errors": {
                        "order": {
                            "code": "missing-fields",
                            "name": "Les informations du client sont necessaires avant d'appliquer une carte de credit"
                        }
                    }
                }), 422

            credit_card = data["credit_card"]
            amount_charged = round((order.total_price_tax or order.total_price) + order.shipping_price, 2)
            amount_charged_cents = int(round(amount_charged * 100))

            pay_payload = {
                "credit_card": credit_card,
                "amount_charged": amount_charged_cents
            }

            try:
                pay_body = json.dumps(pay_payload).encode("utf-8")
                pay_req = urllib.request.Request(
                    PAYMENT_URL,
                    data=pay_body,
                    headers={"Content-Type": "application/json"},
                    method="POST"
                )
                with urllib.request.urlopen(pay_req, timeout=10) as resp:
                    pay_data = json.loads(resp.read().decode("utf-8"))
                pay_status = 200
            except urllib.error.HTTPError as e:
                pay_data = json.loads(e.read().decode("utf-8"))
                pay_status = e.code
            except Exception as e:
                return jsonify({"errors": {"payment": {"code": "service-unavailable", "name": str(e)}}}), 503

            if pay_status != 200:
                errors = pay_data.get("errors", {})
                return jsonify(errors), 422

            cc_info = pay_data.get("credit_card", {})
            transaction = pay_data.get("transaction", {})

            order.cc_name = cc_info.get("name")
            order.cc_first_digits = cc_info.get("first_digits")
            order.cc_last_digits = cc_info.get("last_digits")
            order.cc_expiration_year = cc_info.get("expiration_year")
            order.cc_expiration_month = cc_info.get("expiration_month")
            order.transaction_id = transaction.get("id")
            order.transaction_success = transaction.get("success")
            order.transaction_amount = transaction.get("amount_charged")
            order.paid = True
            order.save()

            return jsonify({"order": order_to_dict(order)}), 200

        else:
            return jsonify({
                "errors": {
                    "order": {
                        "code": "invalid-request",
                        "name": "Requete invalide"
                    }
                }
            }), 422

    return app


def calculate_shipping(total_weight_grams):
    """Return shipping price in dollars based on weight in grams."""
    if total_weight_grams < 500:
        return 5.0
    elif total_weight_grams < 2000:
        return 10.0
    else:
        return 25.0


def order_to_dict(order):
    d = {
        "id": order.id,
        "product": {
            "id": order.product_id,
            "quantity": order.product_quantity,
        },
        "total_price": order.total_price,
        "total_price_tax": order.total_price_tax,
        "email": order.email,
        "shipping_information": {},
        "credit_card": {},
        "transaction": {},
        "paid": order.paid,
        "shipping_price": order.shipping_price,
    }

    if order.shipping_address:
        d["shipping_information"] = {
            "country": order.shipping_country,
            "address": order.shipping_address,
            "postal_code": order.shipping_postal_code,
            "city": order.shipping_city,
            "province": order.shipping_province,
        }

    if order.cc_name:
        d["credit_card"] = {
            "name": order.cc_name,
            "first_digits": order.cc_first_digits,
            "last_digits": order.cc_last_digits,
            "expiration_year": order.cc_expiration_year,
            "expiration_month": order.cc_expiration_month,
        }

    if order.transaction_id:
        d["transaction"] = {
            "id": order.transaction_id,
            "success": order.transaction_success,
            "amount_charged": order.transaction_amount,
        }

    return d


def fetch_and_store_products():
    try:
        req = urllib.request.Request(PRODUCTS_URL)
        with urllib.request.urlopen(req, timeout=10) as resp:
            products = json.loads(resp.read().decode("utf-8")).get("products", [])
        for p in products:
            Product.insert(
                id=p["id"],
                name=p["name"],
                description=p.get("description", ""),
                price=p["price"],
                weight=p.get("weight", 0),
                in_stock=p.get("in_stock", False),
                image=p.get("image", ""),
            ).on_conflict_replace().execute()
    except Exception as e:
        print(f"Could not fetch products: {e}")


app = create_app()
