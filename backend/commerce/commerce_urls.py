from django.conf import settings
from django.urls import path

from .capabilities import CapabilitiesView
from .commerce_views import (
    MockPaymentConfirm, MockPaymentResolve, OrderActions, OrderDetail, OrderListCreate, OrderReceipt, PayWayCallback,
    PaymentCheck, PaymentQRImage, PaymentResolve, PaymentRetry, POSCheckout,
)
from .pos_views import POSCancelPayment, POSLookup, POSOpenSales, POSPickupLookup
from .timeline import OrderTimelineView


urlpatterns = [
    path("capabilities/", CapabilitiesView.as_view(), name="commerce-capabilities"),
    path("orders/", OrderListCreate.as_view(), name="commerce-orders"),
    path("orders/<int:pk>/", OrderDetail.as_view(), name="commerce-order"),
    path("orders/<int:pk>/actions/", OrderActions.as_view(), name="commerce-order-action"),
    path("orders/<int:pk>/receipt/", OrderReceipt.as_view(), name="commerce-order-receipt"),
    path("orders/<int:pk>/timeline/", OrderTimelineView.as_view(), name="commerce-order-timeline"),
    path("pos/sales/", POSCheckout.as_view(), name="commerce-pos-sale"),
    path("pos/sales/open/", POSOpenSales.as_view(), name="commerce-pos-open-sales"),
    path("pos/lookup/", POSLookup.as_view(), name="commerce-pos-lookup"),
    path("pos/pickup/", POSPickupLookup.as_view(), name="commerce-pos-pickup"),
    # Owner-only settlement of a payment review with independent evidence (simulator or provider).
    path("payments/resolve/", PaymentResolve.as_view(), name="commerce-payment-resolve"),
]

_SIMULATOR = settings.SMCS_ENABLE_MOCK_PAYMENTS and settings.SMCS_ENVIRONMENT in {"development", "test"}

# Customer payment actions exist only where a KHQR adapter can be switched on. Each handler and the
# adapter check the current settings again, in case a process changes configuration at runtime.
if _SIMULATOR or settings.SMCS_PAYWAY_ENABLED:
    urlpatterns += [
        path("orders/<int:pk>/payments/retry/", PaymentRetry.as_view(), name="commerce-payment-retry"),
        path("orders/<int:pk>/payments/check/", PaymentCheck.as_view(), name="commerce-payment-check"),
        path("orders/<int:pk>/payments/qr/", PaymentQRImage.as_view(), name="commerce-payment-qr"),
        path("orders/<int:pk>/payments/cancel/", POSCancelPayment.as_view(), name="commerce-pos-payment-cancel"),
        # PayWay posts here (SMCS_PAYWAY_CALLBACK_URL). It answers 404 unless PayWay is fully configured.
        path("payments/payway/callback/", PayWayCallback.as_view(), name="commerce-payway-callback"),
    ]

# Deployment URLs omit every simulator action.
if _SIMULATOR:
    urlpatterns += [
        path("payments/mock/confirm/", MockPaymentConfirm.as_view(), name="commerce-payment-mock"),
        path("payments/mock/resolve/", MockPaymentResolve.as_view(), name="commerce-payment-mock-resolve"),
    ]
