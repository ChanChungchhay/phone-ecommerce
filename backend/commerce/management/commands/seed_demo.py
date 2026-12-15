from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from commerce.models import (
    Brand, Category, DeviceIdentifier, DeviceUnit, ExchangeRate, Inventory, Location, Product, SpecDefinition, Supplier, User,
    Variant,
)
from commerce.stock import apply_movement


DEMO_PASSWORD = "SmcsDemo2026!"
DEMO_ACCOUNTS = [
    ("owner", User.Role.OWNER, "Store", "Owner"),
    ("manager", User.Role.MANAGER, "Store", "Manager"),
    ("cashier", User.Role.CASHIER, "Demo", "Cashier"),
    ("stock", User.Role.STOCK_KEEPER, "Stock", "Keeper"),
    ("customer", User.Role.CUSTOMER, "Demo", "Customer"),
]

DEMO_ITEMS = [
    {
        "title": "iPhone 16 Pro", "brand": "Apple", "category": "smartphones", "image": "iphone", "sku": "APL-IP16P-256",
        "price": "999.00", "cost": "800.00", "quantity": 12, "storage": "256 GB", "ram": "8 GB", "color": "Natural Titanium",
        "feature": "Featured", "warranty": 12,
        "extra_variants": [
            # Out of stock on purpose: the shop must show it and refuse to add it to the bag.
            {"sku": "APL-IP16P-512", "price": "1199.00", "cost": "960.00", "quantity": 0, "storage": "512 GB", "ram": "8 GB",
             "color": "Natural Titanium", "warranty": 12},
            # Pre-owned units are listed one by one (D-31); one has no battery reading yet.
            {"sku": "APL-IP16P-128-U", "price": "749.00", "cost": "590.00", "storage": "128 GB", "ram": "8 GB", "color": "Black Titanium",
             "warranty": 3, "condition": "USED", "units": [("A", 89), ("B", None)]},
        ],
        "description": "A titanium smartphone with a vivid Super Retina XDR display and a pro camera system.",
        "description_km": "ស្មាតហ្វូនស្រោមទីតានីញ៉ូម ជាមួយអេក្រង់ Super Retina XDR និងកាមេរ៉ាកម្រិតអាជីព។",
        "specifications": {"display": "6.3-inch OLED", "chip": "A18 Pro", "camera": "48 MP main", "battery": "Up to 27 hours video", "esim": True},
    },
    {
        "title": "Galaxy S25 Ultra", "brand": "Samsung", "category": "smartphones", "image": "samsung", "sku": "SAM-S25U-256",
        "price": "1199.00", "cost": "920.00", "quantity": 9, "storage": "256 GB", "ram": "12 GB", "color": "Titanium Gray",
        "feature": "Featured", "warranty": 12,
        "extra_variants": [
            {"sku": "SAM-S25U-256-SB", "price": "1199.00", "cost": "920.00", "quantity": 4, "storage": "256 GB", "ram": "12 GB",
             "color": "Titanium Silverblue", "warranty": 12},
        ],
        "description": "A large AMOLED display, built-in S Pen, and a versatile quad-camera system.",
        "description_km": "អេក្រង់ AMOLED ធំ ប៊ិច S Pen និងកាមេរ៉ាចំនួនបួន។",
        "specifications": {"display": "6.9-inch AMOLED", "chip": "Snapdragon 8 Elite", "camera": "200 MP main", "battery": "5000 mAh", "esim": True},
    },
    {
        "title": "Honor Magic7 Pro", "brand": "Honor", "category": "smartphones", "image": "honor", "sku": "HON-M7P-512",
        "price": "899.00", "cost": "660.00", "quantity": 6, "storage": "512 GB", "ram": "12 GB", "color": "Lunar Shadow Grey",
        "feature": "Featured", "warranty": 12,
        "description": "A bright OLED display and a versatile telephoto camera for everyday photography.",
        "description_km": "អេក្រង់ OLED ភ្លឺច្បាស់ និងកាមេរ៉ាថតពីចម្ងាយសម្រាប់ការប្រើប្រាស់ប្រចាំថ្ងៃ។",
        "specifications": {"display": "6.8-inch OLED", "chip": "Snapdragon 8 Elite", "camera": "50 MP main", "esim": None},
    },
    {
        "title": "Google Pixel 9 Pro", "brand": "Google", "category": "pre-owned", "image": "pixel", "sku": "GOO-P9P-128-U",
        "price": "649.00", "cost": "490.00", "quantity": 3, "storage": "128 GB", "ram": "16 GB", "color": "Obsidian",
        "feature": "Featured", "warranty": 3, "units": [("A", 92), ("B", None), ("B", 85)],
        "description": "A pre-owned Pixel with a compact OLED display and Google's camera software.",
        "description_km": "ទូរសព្ទ Pixel មួយទឹកមានអេក្រង់ OLED និងកម្មវិធីកាមេរ៉ារបស់ Google។",
        "specifications": {"display": "6.3-inch OLED", "chip": "Google Tensor G4", "camera": "50 MP main", "esim": True},
    },
    {
        "title": "Wireless Earbuds", "title_km": "កាសឥតខ្សែ", "brand": "SMCS", "category": "accessories", "image": "earbuds",
        "sku": "SMCS-BUDS-BLK", "price": "49.00", "cost": "26.00", "quantity": 31, "storage": "", "ram": "", "color": "Obsidian",
        "feature": "", "warranty": 6, "description": "Bluetooth earbuds with a compact charging case.",
        "description_km": "កាស Bluetooth ជាមួយប្រអប់សាកទំហំតូច។", "specifications": {"connectivity": "Bluetooth", "charging": "USB-C"},
    },
    {
        "title": "30W USB-C Charger", "title_km": "ឆ្នាំងសាក USB-C 30W", "brand": "SMCS", "category": "accessories", "image": "charger",
        "sku": "SMCS-USBC-30W", "price": "24.00", "cost": "12.00", "quantity": 24, "storage": "", "ram": "", "color": "Porcelain",
        "feature": "", "warranty": 6, "description": "A compact 30W wall charger for compatible USB-C devices.",
        "description_km": "ឆ្នាំងសាកទំហំតូច 30W សម្រាប់ឧបករណ៍ដែលត្រូវជាមួយ USB-C។",
        "specifications": {"output": "30 W maximum", "port": "USB-C", "protocol": "USB Power Delivery"},
    },
]


SPEC_DEFINITIONS = [
    ("display", "Display", "អេក្រង់", "TEXT", 10),
    ("chip", "Chip", "បន្ទះឈីប", "TEXT", 20),
    ("camera", "Camera", "កាមេរ៉ា", "TEXT", 30),
    ("battery", "Battery", "ថ្ម", "TEXT", 40),
    ("esim", "eSIM", "eSIM", "BOOLEAN", 50),
    ("connectivity", "Connectivity", "ការតភ្ជាប់", "TEXT", 60),
    ("charging", "Charging", "ការសាក", "TEXT", 70),
    ("output", "Output", "ថាមពលចេញ", "TEXT", 80),
    ("port", "Port", "រន្ធ", "TEXT", 90),
    ("protocol", "Protocol", "ពិធីការ", "TEXT", 100),
]

# Catalog records that are not for sale: a phone-specific accessory kept as a draft until it has a real photo,
# and an archived product. Neither appears in the shop.
EXTRA_PRODUCTS = [
    {"title": "Clear Case for iPhone 16 Pro", "title_km": "ស្រោមថ្លាសម្រាប់ iPhone 16 Pro", "brand": "SMCS", "category": "accessories",
     "sku": "SMCS-CASE-IP16P", "price": "19.00", "cost": "7.00", "color": "Clear", "compatible_with": ["iphone-16-pro"],
     "description": "A slim clear case made only for iPhone 16 Pro. Draft until a product photo is added.",
     "description_km": "ស្រោមថ្លាស្ដើងសម្រាប់តែ iPhone 16 Pro។ ជាសេចក្ដីព្រាងរហូតដល់មានរូបថតផលិតផល។"},
    {"title": "Wired Earphones", "title_km": "កាសមានខ្សែ", "brand": "SMCS", "category": "accessories", "archived": True,
     "sku": "SMCS-WIRED-3.5", "price": "9.00", "cost": "3.00", "color": "White", "compatible_with": [],
     "description": "Discontinued 3.5 mm earphones, kept for order history.",
     "description_km": "កាស 3.5 mm ឈប់លក់ រក្សាទុកសម្រាប់ប្រវត្តិការបញ្ជាទិញ។"},
]


def create_spec_definitions():
    for key, label, label_km, kind, position in SPEC_DEFINITIONS:
        definition, created = SpecDefinition.objects.get_or_create(
            key=key, defaults={"label": label, "label_km": label_km, "kind": kind, "position": position},
        )
        if not created and not definition.label_km:
            definition.label_km = label_km
            definition.save(update_fields=["label_km"])


def receive_demo_stock(variant, location, actor, quantity, units=()):
    stock, created = Inventory.objects.get_or_create(variant=variant, location=location)
    quantity = len(units) or quantity
    if not created or not quantity:
        return
    if variant.track_serial:
        grades = list(units) or [("", None)] * quantity
        for index, (grade, battery) in enumerate(grades, start=1):
            serial = f"DEMO-{variant.sku}-{index:03}"
            unit = DeviceUnit.objects.create(variant=variant, location=location, serial_number=serial,
                                             condition_grade=grade, battery_health=battery, unit_cost=variant.cost)
            DeviceIdentifier.objects.create(unit=unit, kind="SERIAL", value=serial)
    # Sample stock enters through the stock engine like a receipt, at the catalog cost (D-18).
    apply_movement(
        stock, on_hand=quantity, kind="RECEIPT", quantity=quantity, reference="DEMO-CATALOG",
        reason="Initial sample stock", actor=actor, cost_in=None if variant.track_serial else variant.cost,
    )


def create_accounts():
    for username, role, first_name, last_name in DEMO_ACCOUNTS:
        user, created = User.objects.get_or_create(username=username, defaults={
            "email": f"{username}@example.test", "role": role, "first_name": first_name, "last_name": last_name,
        })
        if created:
            user.set_password(DEMO_PASSWORD)
            user.save(update_fields=["password"])


def create_catalog(location, actor):
    categories = {
        slug: Category.objects.get_or_create(slug=slug, defaults={"name": name, "name_km": translated})[0]
        for slug, name, translated in [
            ("smartphones", "Smartphones", "ស្មាតហ្វូន"), ("pre-owned", "Pre-owned", "ទូរសព្ទមួយទឹក"),
            ("accessories", "Accessories", "គ្រឿងបន្ថែម"),
        ]
    }
    products = {}
    for item in DEMO_ITEMS:
        slug = slugify(item["title"])
        brand, _ = Brand.objects.get_or_create(slug=slugify(item["brand"]), defaults={"name": item["brand"]})
        product, _ = Product.objects.get_or_create(slug=slug, defaults={
            "title": item["title"], "title_km": item.get("title_km", item["title"]), "brand": brand,
            "category": categories[item["category"]], "description": item["description"],
            "description_km": item["description_km"], "specifications": item["specifications"],
            "images": [f"/images/{item['image']}.webp"], "feature": item["feature"], "published": True,
        })
        track_serial = item["category"] != "accessories"
        base = {**item, "condition": "USED" if item["category"] == "pre-owned" else "NEW"}
        for entry in [base, *item.get("extra_variants", [])]:
            variant, _ = Variant.objects.get_or_create(sku=entry["sku"], defaults={
                "product": product, "name": " · ".join(filter(None, [entry["storage"], entry["color"]])),
                "storage": entry["storage"], "ram": entry["ram"], "color": entry["color"], "price": Decimal(entry["price"]),
                "cost": Decimal(entry["cost"]), "currency": "USD", "warranty_months": entry["warranty"],
                "warranty_terms": "Sample warranty terms for demonstration.", "track_serial": track_serial,
                "condition": Variant.Condition(entry.get("condition", "NEW")),
            })
            receive_demo_stock(variant, location, actor, entry.get("quantity", 0), entry.get("units", ()))
        products[slug] = product
    accessories = [products["wireless-earbuds"], products["30w-usb-c-charger"]]
    for slug, product in products.items():
        if slug not in {"wireless-earbuds", "30w-usb-c-charger"}:
            product.compatible_products.add(*accessories)
    for item in EXTRA_PRODUCTS:
        product, created = Product.objects.get_or_create(slug=slugify(item["title"]), defaults={
            "title": item["title"], "title_km": item["title_km"], "brand": Brand.objects.get_or_create(slug="smcs", defaults={"name": "SMCS"})[0],
            "category": categories[item["category"]], "description": item["description"], "description_km": item["description_km"],
            "published": False, "archived_at": timezone.now() if item.get("archived") else None,
        })
        variant, _ = Variant.objects.get_or_create(sku=item["sku"], defaults={
            "product": product, "name": item["color"], "color": item["color"], "price": Decimal(item["price"]),
            "cost": Decimal(item["cost"]), "currency": "USD", "warranty_months": 3, "active": not item.get("archived"),
            "warranty_terms": "Sample warranty terms for demonstration.",
        })
        receive_demo_stock(variant, location, actor, 0)
        if created:
            for phone in item["compatible_with"]:
                product.compatible_products.add(products[phone])
                products[phone].compatible_products.add(product)


class Command(BaseCommand):
    help = "Seed a repeatable local sample catalog, inventory, and demo accounts."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo accounts can only be created in debug mode.")
        create_accounts()
        create_spec_definitions()
        location, _ = Location.objects.get_or_create(code="MAIN", defaults={"name": "Main Store"})
        create_catalog(location, User.objects.get(username="owner"))
        Supplier.objects.get_or_create(name="Demo Mobile Supply", defaults={"email": "stock@example.test"})
        if not ExchangeRate.objects.exists():
            # Development only (D-12): the owner enters the real rate in admin; this one says it is a demo.
            ExchangeRate.objects.create(
                rate=Decimal("4100"), effective_from=timezone.now(), created_by=User.objects.get(username="owner"),
                note="Demo rate from seed_demo, not a real rate.",
            )
        self.stdout.write(self.style.SUCCESS("Sample accounts and catalog are ready."))
