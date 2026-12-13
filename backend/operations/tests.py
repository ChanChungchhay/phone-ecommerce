from datetime import datetime
from decimal import Decimal

from django.test import TestCase
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from commerce.models import AuditEvent, Brand, Category, Order, OrderLine, PaymentAttempt, Product, RefundRecord, User, Variant

from .models import CashEntry, OrderNotification
from .reports import BUSINESS_TZ
from .services import close_shift, enqueue_order_event, open_shift, record_cash


class OperationsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create(username="owner", role=User.Role.OWNER)
        cls.cashier = User.objects.create(username="till-1", role=User.Role.CASHIER)
        cls.customer = User.objects.create(username="shopper")
        cls.completed_at = datetime(2026, 12, 13, 9, tzinfo=BUSINESS_TZ)
        cls.order = Order.objects.create(
            number="SMCS-TEST-01", channel="POS", status="COMPLETED", payment_status="PAID",
            fulfillment_status="COMPLETE", fulfillment_method="PICKUP", payment_method="CASH", actor=cls.cashier,
            customer=cls.customer, currency="USD", subtotal="125.00", discount="5.00", total="120.00",
            fulfilled_at=cls.completed_at, idempotency_key="test-order-01", request_hash="test-order-01",
        )
        brand = Brand.objects.create(name="Test Brand", slug="test-brand")
        category = Category.objects.create(name="Test Category", slug="test-category")
        product = Product.objects.create(title="Test Item", brand=brand, category=category, slug="test-item")
        variant = Variant.objects.create(product=product, name="Test Variant", sku="TEST-01", price="125.00")
        OrderLine.objects.create(order=cls.order, variant=variant, name=product.title, sku=variant.sku, quantity=2,
                                 unit_price="62.50", unit_cost="35.00")
        cls.payment = PaymentAttempt.objects.create(order=cls.order, method="CASH", status="PAID", currency="USD",
                                                    amount="120.00", provider="cash", provider_reference="TEST-CASH",
                                                    verified_at=cls.completed_at)

    def test_shift_records_once_and_preserves_count_discrepancy(self):
        with self.assertRaises(ValidationError):
            record_cash(self.cashier, self.order.pk, Decimal("120.00"), "USD")
        open_shift(self.cashier, "Front", "USD", Decimal("40.00"))
        with self.assertRaises(ValidationError):
            open_shift(self.cashier, "Front", "USD", Decimal("40.00"))
        record_cash(self.cashier, self.order.pk, Decimal("120.00"), "USD")
        record_cash(self.cashier, self.order.pk, Decimal("120.00"), "USD")
        record_cash(self.cashier, self.order.pk, Decimal("20.00"), "USD", kind=CashEntry.Kind.REFUND,
                    reference="TEST-REFUND")
        closed = close_shift(self.cashier, Decimal("138.00"))
        self.assertEqual(closed.expected_count, Decimal("140.00"))
        self.assertEqual(closed.entries.count(), 2)
        client = APIClient()
        client.force_authenticate(self.owner)
        result = client.post("/api/v1/admin/cash-shifts/", {"shift_id": closed.pk, "note": "Count reviewed"})
        self.assertEqual(result.status_code, 204)
        closed.refresh_from_db()
        self.assertEqual(closed.reviewed_by, self.owner)

    def test_sales_report_uses_sale_cost_and_records_one_refund(self):
        refund = RefundRecord.objects.create(order=self.order, attempt=self.payment, amount="20.00", currency="USD",
                                             status="COMPLETED", reference="TEST-REFUND", actor=self.owner)
        RefundRecord.objects.filter(pk=refund.pk).update(created_at=self.completed_at)
        client = APIClient()
        client.force_authenticate(self.cashier)
        endpoint = "/api/v1/admin/reports/sales/?start=2026-12-13&end=2026-12-13"
        self.assertEqual(client.get(endpoint).status_code, 403)
        client.force_authenticate(self.owner)
        result = client.get(endpoint)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["rows"], [{
            "period": "2026-12-13", "channel": "POS", "currency": "USD", "quantity": 2, "revenue": "125.00",
            "discounts": "5.00", "cogs": "70.00", "refunds": "20.00", "net_sales": "100.00",
            "gross_profit": "30.00", "cash_received": "120.00", "unpaid_cod": "0.00",
            "verified_gateway_receipts": "0.00", "cod_collected": "0.00",
        }])
        exported = client.get(endpoint + "&output=csv")
        self.assertEqual(exported.status_code, 200)
        self.assertIn(b"2026-12-13,POS,USD,2", exported.content)
        self.assertTrue(AuditEvent.objects.filter(actor=self.owner, action="report.export").exists())

    def test_notifications_are_private_and_deduplicated(self):
        enqueue_order_event(self.order, "COMPLETED")
        enqueue_order_event(self.order, "COMPLETED")
        notice = OrderNotification.objects.get(order=self.order)
        client = APIClient()
        client.force_authenticate(self.cashier)
        self.assertEqual(client.get("/api/v1/account/notifications/").json()["results"], [])
        client.post("/api/v1/account/notifications/", {"id": notice.pk})
        notice.refresh_from_db()
        self.assertIsNone(notice.read_at)
        client.force_authenticate(self.customer)
        self.assertEqual(len(client.get("/api/v1/account/notifications/").json()["results"]), 1)
        client.post("/api/v1/account/notifications/", {"id": notice.pk})
        notice.refresh_from_db()
        self.assertIsNotNone(notice.read_at)
