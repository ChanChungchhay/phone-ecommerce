from django.urls import path

from .reconciliation_views import AcknowledgeView, PaymentDetailView, PaymentListView, SettlementView


urlpatterns = [
    path("admin/payments/", PaymentListView.as_view(), name="admin-payments"),
    path("admin/payments/<int:pk>/", PaymentDetailView.as_view(), name="admin-payment-detail"),
    path("admin/payments/<int:pk>/settlements/", SettlementView.as_view(), name="admin-payment-settle"),
    path("admin/payment-exceptions/<int:pk>/acknowledge/", AcknowledgeView.as_view(), name="admin-payment-acknowledge"),
]
