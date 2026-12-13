from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.text import slugify

from commerce.models import Brand, Category, DeviceIdentifier, DeviceUnit, Inventory, Location, Product, StockMovement, Supplier, User, Variant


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
        "description": "A titanium smartphone with a vivid Super Retina XDR display and a pro camera system.",
        "description_km": "ស្មាតហ្វូនស្រោមទីតានីញ៉ូម ជាមួយអេក្រង់ Super Retina XDR និងកាមេរ៉ាកម្រិតអាជីព។",
        "specifications": {"Display": "6.3-inch OLED", "Chip": "A18 Pro", "Camera": "48 MP main", "Battery": "Up to 27 hours video"},
    },
    {
        "title": "Galaxy S25 Ultra", "brand": "Samsung", "category": "smartphones", "image": "samsung", "sku": "SAM-S25U-256",
        "price": "1199.00", "cost": "920.00", "quantity": 9, "storage": "256 GB", "ram": "12 GB", "color": "Titanium Gray",
        "feature": "Featured", "warranty": 12,
        "description": "A large AMOLED display, built-in S Pen, and a versatile quad-camera system.",
        "description_km": "អេក្រង់ AMOLED ធំ ប៊ិច S Pen និងកាមេរ៉ាចំនួនបួន។",
        "specifications": {"Display": "6.9-inch AMOLED", "Chip": "Snapdragon 8 Elite", "Camera": "200 MP main", "Battery": "5000 mAh"},
    },
    {
        "title": "Honor Magic7 Pro", "brand": "Honor", "category": "smartphones", "image": "honor", "sku": "HON-M7P-512",
        "price": "899.00", "cost": "660.00", "quantity": 6, "storage": "512 GB", "ram": "12 GB", "color": "Lunar Shadow Grey",
        "feature": "Featured", "warranty": 12,
        "description": "A bright OLED display and a versatile telephoto camera for everyday photography.",
        "description_km": "អេក្រង់ OLED ភ្លឺច្បាស់ និងកាមេរ៉ាថតពីចម្ងាយសម្រាប់ការប្រើប្រាស់ប្រចាំថ្ងៃ។",
        "specifications": {"Display": "6.8-inch OLED", "Chip": "Snapdragon 8 Elite", "Camera": "50 MP main"},
    },
    {
        "title": "Google Pixel 9 Pro", "brand": "Google", "category": "pre-owned", "image": "pixel", "sku": "GOO-P9P-128-U",
        "price": "649.00", "cost": "490.00", "quantity": 3, "storage": "128 GB", "ram": "16 GB", "color": "Obsidian",
        "feature": "Featured", "warranty": 3,
        "description": "A pre-owned Pixel with a compact OLED display and Google's camera software.",
        "description_km": "ទូរសព្ទ Pixel មួយទឹកមានអេក្រង់ OLED និងកម្មវិធីកាមេរ៉ារបស់ Google។",
        "specifications": {"Display": "6.3-inch OLED", "Chip": "Google Tensor G4", "Camera": "50 MP main"},
    },
    {
        "title": "Wireless Earbuds", "title_km": "កាសឥតខ្សែ", "brand": "SMCS", "category": "accessories", "image": "earbuds",
        "sku": "SMCS-BUDS-BLK", "price": "49.00", "cost": "26.00", "quantity": 31, "storage": "", "ram": "", "color": "Obsidian",
        "feature": "", "warranty": 6, "description": "Bluetooth earbuds with a compact charging case.",
        "description_km": "កាស Bluetooth ជាមួយប្រអប់សាកទំហំតូច។", "specifications": {"Connectivity": "Bluetooth", "Charging": "USB-C"},
    },
    {
        "title": "30W USB-C Charger", "title_km": "ឆ្នាំងសាក USB-C 30W", "brand": "SMCS", "category": "accessories", "image": "charger",
        "sku": "SMCS-USBC-30W", "price": "24.00", "cost": "12.00", "quantity": 24, "storage": "", "ram": "", "color": "Porcelain",
        "feature": "", "warranty": 6, "description": "A compact 30W wall charger for compatible USB-C devices.",
        "description_km": "ឆ្នាំងសាកទំហំតូច 30W សម្រាប់ឧបករណ៍ដែលត្រូវជាមួយ USB-C។",
        "specifications": {"Output": "30 W maximum", "Port": "USB-C", "Protocol": "USB Power Delivery"},
    },
]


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
        variant, _ = Variant.objects.get_or_create(sku=item["sku"], defaults={
            "product": product, "name": " · ".join(filter(None, [item["storage"], item["color"]])),
            "storage": item["storage"], "ram": item["ram"], "color": item["color"], "price": Decimal(item["price"]),
            "cost": Decimal(item["cost"]), "currency": "USD", "warranty_months": item["warranty"],
            "warranty_terms": "Sample warranty terms for demonstration.", "track_serial": track_serial,
            "condition": Variant.Condition.USED if item["category"] == "pre-owned" else Variant.Condition.NEW,
        })
        stock, created = Inventory.objects.get_or_create(variant=variant, location=location, defaults={"on_hand": item["quantity"]})
        if created:
            if track_serial:
                for index in range(1, stock.on_hand + 1):
                    serial = f"DEMO-{variant.sku}-{index:03}"
                    unit = DeviceUnit.objects.create(variant=variant, location=location, serial_number=serial)
                    DeviceIdentifier.objects.create(unit=unit, kind="SERIAL", value=serial)
            StockMovement.objects.create(
                variant=variant, location=location, kind="RECEIPT", quantity=stock.on_hand, before_on_hand=0,
                after_on_hand=stock.on_hand, before_reserved=0, after_reserved=0, actor=actor,
                reference="DEMO-CATALOG", reason="Initial sample stock",
            )
        products[slug] = product
    accessories = [products["wireless-earbuds"], products["30w-usb-c-charger"]]
    for slug, product in products.items():
        if slug not in {"wireless-earbuds", "30w-usb-c-charger"}:
            product.compatible_products.add(*accessories)


class Command(BaseCommand):
    help = "Seed a repeatable local sample catalog, inventory, and demo accounts."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo accounts can only be created in debug mode.")
        create_accounts()
        location, _ = Location.objects.get_or_create(code="MAIN", defaults={"name": "Main Store"})
        create_catalog(location, User.objects.get(username="owner"))
        Supplier.objects.get_or_create(name="Demo Mobile Supply", defaults={"email": "stock@example.test"})
        self.stdout.write(self.style.SUCCESS("Sample accounts and catalog are ready."))
