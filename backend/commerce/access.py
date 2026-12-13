from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import User


ROLE_CAPABILITIES = {
    User.Role.MANAGER: {
        "manage_catalog", "manage_inventory", "receive_purchase", "read_inventory", "see_cost", "view_orders",
        "fulfill_orders", "cancel_orders", "create_pos", "discount_pos", "manage_returns", "refund_orders",
        "manage_payments", "view_reports", "request_adjustment",
        "manage_notifications",
    },
    User.Role.CASHIER: {"create_pos", "fulfill_orders", "read_inventory"},
    User.Role.STOCK_KEEPER: {"read_inventory", "receive_purchase", "request_adjustment"},
    User.Role.CUSTOMER: set(),
}
CAPABILITIES = set.union(set(), *ROLE_CAPABILITIES.values()) | {"manage_roles", "read_audit"}


def allowed(user, capability):
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser or user.role == User.Role.OWNER:
        return True
    if user.role == User.Role.CUSTOMER:
        return False
    if capability in user.permissions:
        return user.permissions[capability] is True
    return capability in ROLE_CAPABILITIES.get(user.role, set())


class ExpiringTokenAuthentication(TokenAuthentication):
    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        if token.created + timedelta(hours=settings.AUTH_TOKEN_HOURS) <= timezone.now():
            type(token).objects.filter(key=token.key).delete()
            raise AuthenticationFailed("Session expired. Sign in again.")
        return user, token
