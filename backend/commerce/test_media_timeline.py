from io import BytesIO
from tempfile import TemporaryDirectory

from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image, PngImagePlugin
from rest_framework.test import APIClient

from .models import AuditEvent, User
from .services import checkout, record_mock_payment
from .test_commerce import CommerceFixtures


UPLOAD = "/api/v1/admin/media/images/"


def photo():
    buffer = BytesIO()
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Comment", "Synthetic metadata")
    Image.new("RGB", (2000, 1000), "purple").save(buffer, format="PNG", pnginfo=metadata)
    return SimpleUploadedFile("private-original-name.png", buffer.getvalue(), content_type="image/png")


class MediaTests(CommerceFixtures, TestCase):
    def test_normalized_photo_can_be_used_in_catalog_and_strips_metadata(self):
        client = APIClient()
        client.force_authenticate(self.owner)
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            result = client.post(UPLOAD, {"image": photo()}, format="multipart")
            self.assertEqual(result.status_code, 201, result.data)
            self.assertRegex(result.data["url"], r"^/media/catalog/[a-f0-9]{32}\.webp$")
            self.assertEqual((result.data["width"], result.data["height"]), (1600, 800))
            path = result.data["url"].removeprefix("/media/")
            with default_storage.open(path, "rb") as file, Image.open(file) as normalized:
                self.assertEqual(normalized.format, "WEBP")
                self.assertEqual(normalized.size, (1600, 800))
                self.assertFalse({"Comment", "exif", "icc_profile", "xmp"} & normalized.info.keys())

            self.variant(1)  # a published product needs a sellable variant
            updated = client.patch(f"/api/v1/admin/products/{self.product.slug}/", {"images": [result.data["url"]]}, format="json")
            self.assertEqual(updated.status_code, 200, updated.data)
            self.assertEqual(updated.data["images"], [result.data["url"]])
            self.assertTrue(AuditEvent.objects.filter(actor=self.owner, action="catalog.image_upload", target=path).exists())

    def test_upload_respects_capabilities_and_rejects_invalid_photo(self):
        client = APIClient()
        self.assertEqual(client.post(UPLOAD, {"image": photo()}, format="multipart").status_code, 401)
        client.force_authenticate(self.customer)
        self.assertEqual(client.post(UPLOAD, {"image": photo()}, format="multipart").status_code, 403)
        stock = User.objects.create(username="stock", role=User.Role.STOCK_KEEPER)
        client.force_authenticate(stock)
        self.assertEqual(client.post(UPLOAD, {"image": photo()}, format="multipart").status_code, 403)
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            accepted = client.post(UPLOAD, {"image": photo(), "purpose": "device"}, format="multipart")
            self.assertEqual(accepted.status_code, 201, accepted.data)
            invalid = SimpleUploadedFile("invalid.png", b"plain text", content_type="image/png")
            self.assertEqual(client.post(UPLOAD, {"image": invalid, "purpose": "device"}, format="multipart").status_code, 400)

    def test_media_routes_accept_only_generated_photo_paths(self):
        client = APIClient()
        client.force_authenticate(self.owner)
        for invalid in ("/media/catalog/name.svg", "/media/catalog/../other.webp", "/media/elsewhere.webp"):
            response = client.patch(f"/api/v1/admin/products/{self.product.slug}/", {"images": [invalid]}, format="json")
            self.assertEqual(response.status_code, 400, response.data)


@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True)
class TimelineTests(CommerceFixtures, TestCase):
    def test_timeline_projects_real_transitions_and_checks_order_visibility(self):
        order, _ = checkout(actor=self.customer, data=self.checkout_data(self.variant(2)), channel="ONLINE")
        self.action(order, "advance", target_status="PROCESSING")
        self.action(order, "advance", target_status="READY_FOR_PICKUP")
        self.action(order, "cancel", reason="An internal, sensitive note")
        url = f"/api/v1/orders/{order.pk}/timeline/"

        client = APIClient()
        client.force_authenticate(User.objects.create(username="different-customer"))
        self.assertEqual(client.get(url).status_code, 404)
        client.force_authenticate(self.customer)
        response = client.get(url)
        self.assertEqual(response.status_code, 200, response.data)
        events = response.data["results"]
        self.assertEqual([entry["event"] for entry in events], ["PLACED", "PROCESSING", "READY_FOR_PICKUP", "CANCELLED"])
        self.assertTrue(all(set(entry) == {"id", "event", "occurred_at"} for entry in events))
        self.assertNotIn(b"sensitive", response.content)

    def test_pending_payment_review_precedes_verified_receipt_without_duplicate_markers(self):
        payload = self.checkout_data(self.variant(2), method="KHQR_MOCK")
        order, _ = checkout(actor=self.customer, data=payload, channel="ONLINE")
        for reference in ("retry-1", "retry-2"):
            record_mock_payment(order_id=order.pk, actor=self.customer,
                                data={"outcome": "TIMEOUT", "event_reference": reference})
        record_mock_payment(order_id=order.pk, actor=self.customer, data={"outcome": "SUCCESS"})

        client = APIClient()
        client.force_authenticate(self.customer)
        response = client.get(f"/api/v1/orders/{order.pk}/timeline/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([entry["event"] for entry in response.data["results"]], ["PLACED", "PAYMENT_REVIEW", "PAYMENT_VERIFIED"])
