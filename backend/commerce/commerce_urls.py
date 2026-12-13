from django.urls import path

from .capabilities import CapabilitiesView
from .commerce_views import (
    MockPaymentConfirm, MockPaymentResolve, MockPaymentRetry, OrderActions, OrderDetail, OrderListCreate, OrderReceipt,
    POSCheckout,
)
from .timeline import OrderTimelineView


urlpatterns = [
    path("capabilities/", CapabilitiesView.as_view(), name="commerce-capabilities"),
    path("orders/", OrderListCreate.as_view(), name="commerce-orders"),
    path("orders/<int:pk>/", OrderDetail.as_view(), name="commerce-order"),
    path("orders/<int:pk>/actions/", OrderActions.as_view(), name="commerce-order-action"),
    path("orders/<int:pk>/receipt/", OrderReceipt.as_view(), name="commerce-order-receipt"),
    path("orders/<int:pk>/timeline/", OrderTimelineView.as_view(), name="commerce-order-timeline"),
    path("orders/<int:pk>/payments/retry/", MockPaymentRetry.as_view(), name="commerce-payment-retry"),
    path("pos/sales/", POSCheckout.as_view(), name="commerce-pos-sale"),
    path("payments/mock/confirm/", MockPaymentConfirm.as_view(), name="commerce-payment-mock"),
    path("payments/mock/resolve/", MockPaymentResolve.as_view(), name="commerce-payment-mock-resolve"),
]
