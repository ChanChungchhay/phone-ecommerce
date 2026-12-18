from django.urls import path

from .notification_views import DeliveryListView, DeliveryResolutionView, NotificationPreferencesView
from .reports import InventoryReportView, ReconciliationView, SalesReportView
from .views import (
    CashMovementView, NotificationView, RegisterDetailView, RegisterView, RemittanceView, ShiftReviewView, ShiftView,
    StoreProfileView,
)

urlpatterns = [
    path("pos/shifts/", ShiftView.as_view(), name="cash-shifts"),
    path("pos/cash-movements/", CashMovementView.as_view(), name="cash-movements"),
    path("admin/cash-shifts/", ShiftReviewView.as_view(), name="cash-shift-review"),
    path("admin/registers/", RegisterView.as_view(), name="registers"),
    path("admin/registers/<int:pk>/", RegisterDetailView.as_view(), name="register-detail"),
    path("admin/store-profile/", StoreProfileView.as_view(), name="store-profile"),
    path("account/notifications/", NotificationView.as_view(), name="order-notifications"),
    path("account/notification-preferences/", NotificationPreferencesView.as_view(), name="notification-preferences"),
    path("admin/notification-deliveries/", DeliveryListView.as_view(), name="notification-deliveries"),
    path("admin/notification-deliveries/<int:pk>/resolve/", DeliveryResolutionView.as_view(), name="notification-delivery-resolve"),
    path("admin/reports/sales/", SalesReportView.as_view(), name="sales-report"),
    path("admin/reports/inventory/", InventoryReportView.as_view(), name="inventory-report"),
    path("admin/reports/reconciliation/", ReconciliationView.as_view(), name="payment-reconciliation"),
    path("admin/courier-remittances/", RemittanceView.as_view(), name="courier-remittance"),
]
