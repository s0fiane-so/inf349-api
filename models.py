from peewee import (
    SqliteDatabase,
    Model,
    IntegerField,
    FloatField,
    BooleanField,
    TextField,
    CharField,
)

db = SqliteDatabase(None)


class BaseModel(Model):
    class Meta:
        database = db


class Product(BaseModel):
    id = IntegerField(primary_key=True)
    name = CharField()
    description = TextField(default="")
    price = FloatField()
    weight = IntegerField(default=0)
    in_stock = BooleanField(default=False)
    image = CharField(default="")

    class Meta:
        table_name = "product"


class Order(BaseModel):
    product_id = IntegerField()
    product_quantity = IntegerField()
    total_price = FloatField()
    total_price_tax = FloatField(null=True)
    shipping_price = FloatField()
    email = CharField(null=True)
    paid = BooleanField(default=False)

    # Informations sur la livraison
    shipping_country = CharField(null=True)
    shipping_address = CharField(null=True)
    shipping_postal_code = CharField(null=True)
    shipping_city = CharField(null=True)
    shipping_province = CharField(null=True)

    # Carte de crédit (enregistrée après le paiement)
    cc_name = CharField(null=True)
    cc_first_digits = CharField(null=True)
    cc_last_digits = CharField(null=True)
    cc_expiration_year = IntegerField(null=True)
    cc_expiration_month = IntegerField(null=True)

    # Transaction
    transaction_id = CharField(null=True)
    transaction_success = BooleanField(null=True)
    transaction_amount = IntegerField(null=True)

    class Meta:
        table_name = "order"


def init_db_tables():
    db.connect(reuse_if_open=True)
    db.create_tables([Product, Order], safe=True)
