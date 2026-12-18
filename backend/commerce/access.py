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
# Owner-only by default; the owner may grant them to a person (manage_roles excepted).
CAPABILITIES = set.union(set(), *ROLE_CAPABILITIES.values()) | {
    "manage_roles", "read_audit", "manage_exchange_rate", "manage_delivery",
    # Phase 10: settle a real provider payment outside the provider (manual unpaid, manual refund) with bank evidence.
    "resolve_provider_payments",
    # Phase 11: registers and receipt details; cash differences above the D-08 limit; POS discounts above D-07's.
    "manage_store", "review_cash_escalations", "discount_pos_unlimited",
}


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
