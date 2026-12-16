"""Check the deployment boundary independently, then exercise the payment scenarios on SQLite."""

import os
from pathlib import Path
import secrets
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[3]
MANAGE = [sys.executable, str(ROOT / "backend" / "manage.py")]
BOUNDARY = """
from django.urls import Resolver404, resolve
from commerce.gateways import GatewayError, gateway_for
from commerce.services import mock_payments_enabled

if mock_payments_enabled():
    raise RuntimeError("Simulation is enabled in a deployment environment.")
try:
    gateway_for("mock")
except GatewayError:
    pass
else:
    raise RuntimeError("The mock adapter was selectable.")
for path in ("/api/v1/payments/mock/confirm/", "/api/v1/payments/mock/resolve/", "/api/v1/orders/1/payments/retry/"):
    try:
        resolve(path)
    except Resolver404:
        continue
    raise RuntimeError("Unexpected simulation route " + path)
"""


def main():
    env = {**os.environ, "DB_ENGINE": "sqlite", "DB_NAME": ":memory:", "DJANGO_DEBUG": "0",
           "DJANGO_SECRET_KEY": secrets.token_urlsafe(60), "STOREFRONT_ORIGIN": "https://shop.example.test",
           "DJANGO_ALLOWED_HOSTS": "shop.example.test", "SMCS_ENABLE_MOCK_PAYMENTS": "1", "ENABLE_MOCK_PAYMENTS": "1"}
    for environment in ("staging", "production"):
        subprocess.run(
            [*MANAGE, "shell", "-c", BOUNDARY], cwd=ROOT,
            env={**env, "SMCS_ENVIRONMENT": environment}, check=True,
        )
        print(f"PASS {environment} blocks mock routes and adapter even with both flags set.", flush=True)
    subprocess.run(
        [*MANAGE, "test", "commerce.test_gateways", "commerce.test_payments", "commerce.test_reconciliation"],
        cwd=ROOT, env={**env, "DJANGO_DEBUG": "1", "SMCS_ENVIRONMENT": "test"}, check=True,
    )


if __name__ == "__main__":
    main()
