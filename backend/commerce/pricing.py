"""Prices, delivery fees and totals (BR-13, BR-15). The server is the only source of a total.

The bag, the checkout review, online checkout and the POS all price through `price_lines`, so a
customer confirms exactly the figure the order will store. Money is Decimal throughout (D-13):
dollar amounts are kept to the cent and riel amounts to the whole riel, rounded half-up once.
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import F, Sum
from rest_framework.exceptions import ValidationError

from .models import DeliveryZone, Inventory, Variant
from .stock import MAIN_LOCATION, Conflict

ZERO = Decimal("0.00")
MAX_ORDER_AMOUNT = Decimal("999999999999.99")
STEPS = {"USD": Decimal("0.01"), "KHR": Decimal("1")}


def round_money(value, currency):
    """D-13: dollars to the cent and riel to the whole riel, half-up; stored with two decimals."""
    return Decimal(value).quantize(STEPS.get(currency, Decimal("0.01")), rounding=ROUND_HALF_UP).quantize(Decimal("0.01"))


@dataclass(frozen=True)
class Quote:
    currency: str
    subtotal: Decimal
    discount: Decimal
    shipping: Decimal
    tax: Decimal
    total: Decimal
    zone: DeliveryZone | None

    def as_dict(self):
        return {
            "currency": self.currency, "subtotal": str(self.subtotal), "discount": str(self.discount),
            "shipping": str(self.shipping), "tax": str(self.tax), "total": str(self.total),
            "zone": self.zone.pk if self.zone else None,
        }


def sellable_variants(variant_ids, channel):
    """Active variants of products that are not archived; online also needs the product published."""
    variants = Variant.objects.select_related("product").filter(
        pk__in=set(variant_ids), active=True, product__archived_at__isnull=True,
    )
    if channel == "ONLINE":
        variants = variants.filter(product__published=True)
    return {variant.pk: variant for variant in variants}


def available_counts(variant_ids):
    """Sellable stock now at the main store: on hand minus reserved. Reading it reserves nothing."""
    rows = Inventory.objects.filter(variant_id__in=set(variant_ids), location__code=MAIN_LOCATION).values("variant_id").annotate(
        free=Sum(F("on_hand") - F("reserved")),
    )
    return {row["variant_id"]: max(row["free"] or 0, 0) for row in rows}


def one_currency(variants):
    currencies = {variant.currency for variant in variants}
    if len(currencies) > 1:
        raise ValidationError({"items": "Use a single currency for each order. Check out items priced in USD and in KHR separately."})
    return currencies.pop() if currencies else "USD"


def delivery_zone(fulfillment, zone_id, payment_method):
    """The zone for a delivery, checked against cash-on-delivery rules (D-23, D-24). Pickup has none."""
    if fulfillment != "DELIVERY":
        return None
    if not zone_id:
        raise ValidationError({"zone": "Choose a delivery area."})
    zone = DeliveryZone.objects.filter(pk=zone_id, active=True).first()
    if zone is None:
        raise ValidationError({"zone": "This delivery area is not available. Choose another one."})
    if payment_method == "COD" and not zone.cod_allowed:
        raise ValidationError({"payment_method": f"Cash on delivery is not offered for {zone.name}. Choose another payment method."})
    return zone


def price_lines(lines, *, fulfillment, zone=None, discount=ZERO):
    """Totals for (variant, quantity) pairs that share one currency. `discount` is a POS discount already checked."""
    currency = one_currency(variant for variant, _ in lines)
    subtotal = round_money(sum((variant.price * quantity for variant, quantity in lines), ZERO), currency)
    shipping = round_money(zone.fee(currency), currency) if fulfillment == "DELIVERY" and zone else ZERO
    discount = round_money(discount, currency)
    tax = ZERO  # D-15 is blocked: no tax until the accountant confirms registration, rate and display.
    total = subtotal + shipping + tax - discount
    if max(subtotal, total) > MAX_ORDER_AMOUNT:
        raise ValidationError({"items": "The total exceeds the maximum order amount."})
    return Quote(currency, subtotal, discount, shipping, tax, total, zone)


def require_expected_total(quote, expected_total):
    """A shopper confirms a total; if the server's total differs, nothing is ordered (AT-BR13-3)."""
    if expected_total != quote.total:
        raise Conflict({
            "detail": "The order total changed. Confirm the current total and retry.",
            **{key: value for key, value in quote.as_dict().items() if key != "zone"},
        })
