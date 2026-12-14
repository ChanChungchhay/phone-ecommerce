"""Phase 03 foundation: request IDs, redacted logs, JSON server errors, health and readiness, settings defaults."""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

from django.http import HttpResponse
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import path

from smcs.logs import JsonFormatter, RedactFilter, RequestIdFilter, bind_request_id, redact, unbind_request_id


def fail(request):
    raise RuntimeError("password=hunter2-should-not-leak")


def fine(request):
    return HttpResponse("ok")


urlpatterns = [path("api/v1/fail/", fail), path("fail/", fail), path("fine/", fine)]
handler500 = "smcs.observability.server_error"


class RequestIdTests(TestCase):
    def test_each_response_gets_a_new_request_id(self):
        first = self.client.get("/health/")
        second = self.client.get("/health/")
        self.assertRegex(first["X-Request-ID"], r"^[0-9a-f]{32}$")
        self.assertNotEqual(first["X-Request-ID"], second["X-Request-ID"])

    def test_plain_upstream_id_is_kept(self):
        response = self.client.get("/health/", headers={"X-Request-ID": "nginx-7f3a9c21"})
        self.assertEqual(response["X-Request-ID"], "nginx-7f3a9c21")

    def test_unsafe_upstream_id_is_replaced(self):
        for unsafe in ["short", "has spaces in it", "line\rbreak-0000", "x" * 65]:
            with self.subTest(unsafe=unsafe):
                response = self.client.get("/health/", headers={"X-Request-ID": unsafe})
                self.assertRegex(response["X-Request-ID"], r"^[0-9a-f]{32}$")


@override_settings(ROOT_URLCONF="smcs.tests")
class ServerErrorTests(SimpleTestCase):
    def setUp(self):
        self.client = Client(raise_request_exception=False)

    def test_api_error_is_problem_json_with_the_request_id(self):
        with self.assertLogs("django.request", "ERROR"):
            response = self.client.get("/api/v1/fail/")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response["Content-Type"], "application/problem+json")
        body = response.json()
        self.assertEqual(body["code"], "SERVER_ERROR")
        self.assertEqual(body["status"], 500)
        self.assertEqual(body["request_id"], response["X-Request-ID"])
        self.assertNotIn("hunter2", response.content.decode())

    def test_page_error_stays_html(self):
        with self.assertLogs("django.request", "ERROR"):
            response = self.client.get("/fail/")
        self.assertEqual(response.status_code, 500)
        self.assertTrue(response["Content-Type"].startswith("text/html"))
        self.assertIn("X-Request-ID", response)


class HealthTests(TestCase):
    def test_health_and_ready(self):
        self.assertEqual(self.client.get("/health/").json(), {"status": "ok"})
        response = self.client.get("/health/ready/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready", "checks": {"database": True, "migrations": True}})

    def test_pending_migrations_are_not_ready(self):
        with mock.patch("smcs.health.MigrationExecutor.migration_plan", return_value=[("pending", False)]):
            with self.assertLogs("django.request", "ERROR") as logs:
                response = self.client.get("/health/ready/")
        self.assertEqual(response.status_code, 503)
        # The 5xx log line is written after the middleware returns; it still carries the request ID.
        RequestIdFilter().filter(logs.records[0])
        self.assertEqual(logs.records[0].request_id, response["X-Request-ID"])
        self.assertEqual(response.json(), {"status": "not_ready", "checks": {"database": True, "migrations": False}})

    def test_database_failure_is_not_ready(self):
        with mock.patch("smcs.health.connections") as databases:
            databases.__getitem__.return_value.cursor.side_effect = RuntimeError("database down")
            with self.assertLogs("django.request", "ERROR"):
                response = self.client.get("/health/ready/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["checks"], {"database": False, "migrations": False})


class RedactionTests(SimpleTestCase):
    def test_secrets_and_emails_are_removed(self):
        cases = {
            "login failed password=Example-Antler-934 for user 4": "login failed password=[REDACTED] for user 4",
            '{"password": "abc12345", "username": "cashier"}': '{"password": "[REDACTED]", "username": "cashier"}',
            "Authorization: Token 9f8e7d6c5b4a39281706": "Authorization: [REDACTED]",
            "header was Bearer eyJhbGciOi.payload.sig": "header was Bearer [REDACTED]",
            "bot 123456789:AAHexampleexampleexampleexample12345 rejected": "bot [REDACTED] rejected",
            "reset sent to shopper@example.test": "reset sent to [EMAIL]",
            "DJANGO_SECRET_KEY=abcdef0123456789": "DJANGO_SECRET_KEY=[REDACTED]",
            "pickup_code: 482913": "pickup_code: [REDACTED]",
            "smcs_session=k2l9x8w7v6u5t4s3; csrftoken=q1w2e3r4": "smcs_session=[REDACTED]; csrftoken=[REDACTED]",
            "order SMCS-2199 paid 97.00 USD": "order SMCS-2199 paid 97.00 USD",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(redact(raw), expected)

    def test_log_lines_carry_the_request_id_and_hide_secrets(self):
        record = logging.LogRecord("smcs", logging.ERROR, __file__, 1, "token=%s for %s", ("abcd1234efgh", "a@b.co"), None)
        token = bind_request_id("req-12345678")
        try:
            RequestIdFilter().filter(record)
        finally:
            unbind_request_id(token)
        RedactFilter().filter(record)
        try:
            raise ValueError("secret=topsecretvalue")
        except ValueError:
            record.exc_info = sys.exc_info()
        line = json.loads(JsonFormatter().format(record))
        self.assertEqual(line["request_id"], "req-12345678")
        self.assertEqual(line["message"], "token=[REDACTED] for [EMAIL]")
        self.assertEqual(line["level"], "ERROR")
        self.assertIn("secret=[REDACTED]", line["exception"])
        self.assertNotIn("topsecretvalue", line["exception"])


class SettingsDefaultTests(SimpleTestCase):
    """Importing the settings in a clean process shows what a server gets when nothing is configured."""

    def settings_in_clean_process(self, **env):
        clean = {key: value for key, value in os.environ.items() if not key.startswith(("DJANGO_", "SMCS_", "DB_"))}
        clean.update(env)
        return subprocess.run(
            [sys.executable, "-c", "import smcs.settings as s; print(s.DEBUG, s.LOGGING['handlers']['console']['formatter'])"],
            cwd=Path(__file__).resolve().parent.parent, env=clean, capture_output=True, text=True, timeout=60,
        )

    def test_served_code_defaults_to_debug_off(self):
        result = self.settings_in_clean_process()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY is required when debug is disabled", result.stderr)

    def test_debug_off_logs_json_lines(self):
        result = self.settings_in_clean_process(
            DJANGO_SECRET_KEY="phase03-settings-test-key-7Hq2mVx9Lr4Tz8Kc1Nb6Pw3Js5Yd0Fg",
            STOREFRONT_ORIGIN="https://shop.example.test",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), ["False", "json"])

    def test_manage_py_turns_debug_on_for_local_commands(self):
        source = (Path(__file__).resolve().parent.parent / "manage.py").read_text(encoding="utf-8")
        self.assertIn('os.environ.setdefault("DJANGO_DEBUG", "1")', source)
