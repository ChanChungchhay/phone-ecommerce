from django.urls import path

from .count_views import (
    SerializedCountInventoryView,
    SerializedCountListView,
    SerializedCountReviewView,
    SerializedUnitInspectionView,
)


urlpatterns = [
    path("admin/inventory/<int:pk>/serialized-count/", SerializedCountInventoryView.as_view(), name="serialized-count-inventory"),
    path("admin/serialized-counts/", SerializedCountListView.as_view(), name="serialized-counts"),
    path("admin/serialized-counts/<int:pk>/review/", SerializedCountReviewView.as_view(), name="review-serialized-count"),
    path("admin/inventory/<int:pk>/units/<int:unit_id>/inspection/", SerializedUnitInspectionView.as_view(), name="inspect-serialized-unit"),
]
