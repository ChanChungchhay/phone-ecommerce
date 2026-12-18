import os
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from smcs.logs import logging_config


BASE_DIR = Path(__file__).resolve().parent.parent


def env_flag(name, default=False):
    return os.environ.get(name, str(default)).lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [part.strip() for part in os.environ.get(name, default).split(",") if part.strip()]


def env_positive_int(name, default):
    try:
        value = int(os.environ.get(name, default))
        if value < 1:
            raise ValueError
    except ValueError as error:
        raise ImproperlyConfigured(f"{name} must be a positive integer.") from error
    return value


def env_decimal(name, default, unit, maximum):
    try:
        value = Decimal(os.environ.get(name, default))
        if not value.is_finite() or not 0 <= value <= maximum or value != value.quantize(Decimal(unit)):
            raise InvalidOperation
    except InvalidOperation as error:
        raise ImproperlyConfigured(f"{name} has an invalid amount.") from error
    return value


# Served code (WSGI, Docker images) defaults to debug off. manage.py turns it on for local commands; see manage.py.
DEBUG = env_flag("DJANGO_DEBUG", False)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")
if not DEBUG and (
    not SECRET_KEY or len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5
    or SECRET_KEY.startswith(("django-insecure-", "smcs-compose-development-"))
):
    raise ImproperlyConfigured("A generated deployment-specific DJANGO_SECRET_KEY is required when debug is disabled.")
SECRET_KEY = SECRET_KEY or "django-insecure-smcs-local-development-only-ysvkwzrgo6"
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]" if DEBUG else "")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")
SMCS_ENVIRONMENT = os.environ.get("SMCS_ENVIRONMENT", "production").strip().lower()
SMCS_ENABLE_MOCK_PAYMENTS = (
    DEBUG and SMCS_ENVIRONMENT in {"development", "test"}
    and env_flag("SMCS_ENABLE_MOCK_PAYMENTS", env_flag("ENABLE_MOCK_PAYMENTS", True))
)
ENABLE_MOCK_PAYMENTS = SMCS_ENABLE_MOCK_PAYMENTS
# Stock holds for unpaid online orders (D-21, D-22). Cash on delivery holds until staff deliver or cancel.
SMCS_KHQR_HOLD_MINUTES = env_positive_int("SMCS_KHQR_HOLD_MINUTES", "15")
SMCS_PICKUP_HOLD_HOURS = env_positive_int("SMCS_PICKUP_HOLD_HOURS", "48")
# ABA PayWay KHQR (D-34, Phase 10). Off unless switched on. Sandbox unless the owner approves live use in writing;
# commerce/payway.py refuses a sandbox gateway in production and a live gateway anywhere else. Keys stay server-side.
SMCS_PAYWAY_ENABLED = env_flag("SMCS_PAYWAY_ENABLED", False)
SMCS_PAYWAY_ENVIRONMENT = os.environ.get("SMCS_PAYWAY_ENVIRONMENT", "sandbox").strip().lower()
SMCS_PAYWAY_LIVE_APPROVED = env_flag("SMCS_PAYWAY_LIVE_APPROVED", False)
SMCS_PAYWAY_MERCHANT_ID = os.environ.get("SMCS_PAYWAY_MERCHANT_ID", "").strip()
SMCS_PAYWAY_API_KEY = os.environ.get("SMCS_PAYWAY_API_KEY", "").strip()
SMCS_PAYWAY_QR_TEMPLATE = os.environ.get("SMCS_PAYWAY_QR_TEMPLATE", "").strip()
# Public HTTPS address of /api/v1/payments/payway/callback/; its domain must be whitelisted in the PayWay profile.
SMCS_PAYWAY_CALLBACK_URL = os.environ.get("SMCS_PAYWAY_CALLBACK_URL", "").strip()
# Optional. When set, callbacks must carry a valid X-PayWay-HMAC-SHA512 header. A callback only triggers a status check.
SMCS_PAYWAY_CALLBACK_SECRET = os.environ.get("SMCS_PAYWAY_CALLBACK_SECRET", "").strip()
SMCS_PAYWAY_TIMEOUT_SECONDS = env_positive_int("SMCS_PAYWAY_TIMEOUT_SECONDS", "10")
# Delivery fees live on delivery zones (D-23), which the owner edits in Admin > Delivery.
SMCS_POS_DISCOUNT_RATE = env_decimal("SMCS_POS_DISCOUNT_RATE", "0.10", "0.0001", Decimal("1"))
# D-08: a closing count that differs by more than this (USD, or its riel value at the current rate) goes to the owner.
SMCS_CASH_OWNER_REVIEW_USD = env_decimal("SMCS_CASH_OWNER_REVIEW_USD", "5.00", "0.01", Decimal("100000"))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "commerce",
    "operations",
]

MIDDLEWARE = [
    "smcs.observability.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "smcs.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]
WSGI_APPLICATION = "smcs.wsgi.application"
AUTH_USER_MODEL = "commerce.User"

if os.environ.get("DB_ENGINE", "sqlite").lower() == "mysql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ.get("DB_NAME", "smcs"),
            "USER": os.environ.get("DB_USER", "smcs"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
            "PORT": os.environ.get("DB_PORT", "3306"),
            # utf8mb4 for Khmer text, strict mode so bad values fail instead of being truncated.
            "OPTIONS": {"charset": "utf8mb4", "init_command": "SET sql_mode='STRICT_TRANS_TABLES'"},
            "CONN_HEALTH_CHECKS": True,
            "TEST": {"CHARSET": "utf8mb4"},
        },
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.environ.get("DB_NAME", BASE_DIR / "db.sqlite3"),
            "OPTIONS": {"timeout": 20, "transaction_mode": "IMMEDIATE"},
        },
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["commerce.sessions.AppSessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 24,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {"anon": "1200/hour", "user": "3600/hour", "identity": "30/hour", "payment_callback": "120/minute",
                                "payment_check": "20/minute", "pos_lookup": "240/minute", "pickup_lookup": "30/minute"},
    "NUM_PROXIES": 1 if env_flag("DJANGO_TRUST_CLIENT_PROXY") else 0,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}
SPECTACULAR_SETTINGS = {
    "TITLE": "Smart Mobile Commerce System",
    "VERSION": "1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "DeviceUnitStatus": "commerce.models.DeviceUnit.Status",
        "SerializedStockCountStatus": "commerce.models.SerializedStockCount.Status",
        # Phase 06 added a second "kind" choice set; both names are pinned so the Phase 05 name stays.
        "KindEnum": "commerce.models.SpecDefinition.Kind",
        "StockActionKind": "commerce.models.StockAction.Kind",
        # Phase 07: the catalog metadata lists conditions on sale with the variant's choice set.
        "ConditionEnum": "commerce.models.Variant.Condition",
        # Phase 08: the bag quote shares the online checkout's payment choices; the Phase 07 name stays.
        "OnlineCheckoutPaymentMethodEnum": "commerce.commerce_views.ONLINE_PAYMENT_METHODS",
        "RoleEnum": "commerce.models.User.Role",
        "StaffRole": "commerce.account_views.STAFF_ROLE_CHOICES",
        # Phase 11: cash paid into or out of the drawer is a third "kind" choice set.
        "CashMovementKind": "operations.models.CashMovement.Kind",
    },
}

# Cookie sessions (ADR-0003). Staff: idle timeout and absolute lifetime. Customers: fixed lifetime.
SMCS_STAFF_IDLE_MINUTES = env_positive_int("SMCS_STAFF_IDLE_MINUTES", "30")
SMCS_STAFF_SESSION_HOURS = env_positive_int("SMCS_STAFF_SESSION_HOURS", "12")
SMCS_CUSTOMER_SESSION_DAYS = env_positive_int("SMCS_CUSTOMER_SESSION_DAYS", "14")
SMCS_LOGIN_FAILURE_LIMIT = env_positive_int("SMCS_LOGIN_FAILURE_LIMIT", "5")
SMCS_LOGIN_FAILURE_MINUTES = env_positive_int("SMCS_LOGIN_FAILURE_MINUTES", "15")
SESSION_COOKIE_AGE = SMCS_CUSTOMER_SESSION_DAYS * 24 * 3600
SESSION_COOKIE_NAME = "smcs_session"  # The name in docs/api/README.md.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
PASSWORD_RESET_TIMEOUT = env_positive_int("DJANGO_PASSWORD_RESET_TIMEOUT", "1800")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "SMCS <noreply@localhost>")
EMAIL_BACKEND = os.environ.get("DJANGO_EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.environ.get("DJANGO_EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("DJANGO_EMAIL_PORT", "25"))
EMAIL_HOST_USER = os.environ.get("DJANGO_EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("DJANGO_EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_flag("DJANGO_EMAIL_USE_TLS")
EMAIL_TIMEOUT = 5
STOREFRONT_ORIGIN = os.environ.get("STOREFRONT_ORIGIN", "http://localhost:5173")
if not DEBUG:
    origin_error = "STOREFRONT_ORIGIN must be the storefront HTTPS origin when debug is disabled."
    try:
        origin = urlsplit(STOREFRONT_ORIGIN)
        port = origin.port
    except ValueError as error:
        raise ImproperlyConfigured(origin_error) from error
    if (
        origin.scheme != "https" or not origin.hostname or port == 0
        or origin.username is not None or origin.password is not None
        or origin.path not in {"", "/"} or origin.query or origin.fragment
    ):
        raise ImproperlyConfigured(origin_error)
    STOREFRONT_ORIGIN = f"https://{origin.netloc}"
SMCS_EMAIL_NOTIFICATIONS_ENABLED = env_flag("SMCS_EMAIL_NOTIFICATIONS_ENABLED")
SMCS_TELEGRAM_NOTIFICATIONS_ENABLED = env_flag("SMCS_TELEGRAM_NOTIFICATIONS_ENABLED")
SMCS_TELEGRAM_BOT_TOKEN = os.environ.get("SMCS_TELEGRAM_BOT_TOKEN", "")
SMCS_TELEGRAM_CHAT_ID = os.environ.get("SMCS_TELEGRAM_CHAT_ID", "")

# Timestamps are stored in UTC (USE_TZ); business dates and reports use the store time zone.
TIME_ZONE = "Asia/Phnom_Penh"
LANGUAGE_CODE = "en-us"
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.environ.get("SMCS_MEDIA_ROOT", BASE_DIR / "media"))
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024

SMCS_LOG_LEVEL = os.environ.get("SMCS_LOG_LEVEL", "INFO").upper()
if SMCS_LOG_LEVEL not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
    raise ImproperlyConfigured("SMCS_LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL.")
# JSON lines for shared environments, readable lines for local work. Both carry the request ID and redact secrets.
LOGGING = logging_config(SMCS_LOG_LEVEL, env_flag("SMCS_LOG_JSON", not DEBUG))

if not DEBUG:
    SECURE_SSL_REDIRECT = env_flag("DJANGO_SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "31536000"))
    if env_flag("DJANGO_TRUST_HTTPS_PROXY"):
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
