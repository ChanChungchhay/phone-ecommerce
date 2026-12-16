from django.contrib import admin
from django.conf import settings
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView

from commerce import account_views as account
from commerce import cart_views as cart
from commerce import catalog_views as catalog
from commerce import inventory_views as inventory
from commerce import storefront_views as storefront
from commerce.media import CATALOG_IMAGE_ROUTE, CatalogImageUploadView, catalog_image
from smcs.health import health, ready


handler500 = "smcs.observability.server_error"

urlpatterns = [
    path("health/", health, name="health"),
    path("health/ready/", ready, name="ready"),
    path("django-admin/", admin.site.urls),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/v1/auth/csrf/", account.CsrfView.as_view(), name="csrf"),
    path("api/v1/auth/session/", account.CurrentSessionView.as_view(), name="current-session"),
    path("api/v1/auth/login/", account.LoginView.as_view(), name="login"),
    path("api/v1/auth/register/", account.RegistrationView.as_view(), name="register"),
    path("api/v1/auth/logout/", account.LogoutView.as_view(), name="logout"),
    path("api/v1/auth/me/", account.ProfileView.as_view(), name="profile"),
    path("api/v1/auth/password/", account.PasswordChangeView.as_view(), name="password-change"),
    path("api/v1/auth/recovery/", account.RecoveryView.as_view(), name="password-recovery"),
    path("api/v1/auth/reset/", account.ResetView.as_view(), name="password-reset"),
    path("api/v1/account/addresses/", account.AddressListView.as_view(), name="addresses"),
    path("api/v1/account/addresses/<int:pk>/", account.AddressDetailView.as_view(), name="address"),
    path("api/v1/account/warranties/", account.WarrantyListView.as_view(), name="warranties"),
    path("api/v1/admin/audit/", account.AuditListView.as_view(), name="audit"),
    path("api/v1/admin/staff/", account.StaffListView.as_view(), name="staff"),
    path("api/v1/admin/staff/<int:pk>/", account.StaffDetailView.as_view(), name="staff-detail"),
    path("api/v1/catalog/products/", catalog.CatalogListView.as_view(), name="catalog"),
    path("api/v1/catalog/products/<slug:slug>/", catalog.CatalogDetailView.as_view(), name="product"),
    path("api/v1/catalog/metadata/", catalog.CatalogMetadataView.as_view(), name="catalog-metadata"),
    path("api/v1/catalog/variants/<int:pk>/units/", catalog.CatalogUsedUnitsView.as_view(), name="catalog-used-units"),
    path("api/v1/catalog/exchange-rate/", storefront.PublicExchangeRateView.as_view(), name="exchange-rate"),
    path("api/v1/wishlist/", storefront.WishlistView.as_view(), name="wishlist"),
    path("api/v1/wishlist/<int:pk>/", storefront.WishlistItemView.as_view(), name="wishlist-item"),
    path("api/v1/admin/exchange-rates/", storefront.AdminExchangeRateView.as_view(), name="admin-exchange-rates"),
    path("api/v1/delivery-zones/", cart.PublicDeliveryZoneView.as_view(), name="delivery-zones"),
    path("api/v1/admin/delivery-zones/", cart.AdminDeliveryZoneView.as_view(), name="admin-delivery-zones"),
    path("api/v1/admin/delivery-zones/<int:pk>/", cart.AdminDeliveryZoneDetailView.as_view(), name="admin-delivery-zone"),
    path("api/v1/cart/", cart.CartView.as_view(), name="cart"),
    path("api/v1/cart/items/", cart.CartItemsView.as_view(), name="cart-items"),
    path("api/v1/cart/items/<int:pk>/", cart.CartItemView.as_view(), name="cart-item"),
    path("api/v1/cart/merge/", cart.CartMergeView.as_view(), name="cart-merge"),
    path("api/v1/cart/accept-prices/", cart.CartAcceptPricesView.as_view(), name="cart-accept-prices"),
    path("api/v1/checkout/quote/", cart.QuoteView.as_view(), name="checkout-quote"),
    path("api/v1/orders/<int:pk>/history/", cart.OrderHistoryView.as_view(), name="order-history"),
    path("api/v1/admin/products/", catalog.AdminCatalogListView.as_view(), name="admin-products"),
    path("api/v1/admin/products/<slug:slug>/", catalog.AdminCatalogDetailView.as_view(), name="admin-product"),
    path("api/v1/admin/brands/", catalog.AdminBrandView.as_view(), name="admin-brands"),
    path("api/v1/admin/categories/", catalog.AdminCategoryView.as_view(), name="admin-categories"),
    path("api/v1/admin/brands/<slug:slug>/", catalog.AdminBrandDetailView.as_view(), name="admin-brand"),
    path("api/v1/admin/categories/<slug:slug>/", catalog.AdminCategoryDetailView.as_view(), name="admin-category"),
    path("api/v1/admin/spec-definitions/", catalog.AdminSpecDefinitionView.as_view(), name="admin-spec-definitions"),
    path("api/v1/admin/spec-definitions/<str:key>/", catalog.AdminSpecDefinitionDetailView.as_view(), name="admin-spec-definition"),
    path("api/v1/admin/media/images/", CatalogImageUploadView.as_view(), name="admin-image-upload"),
    path("api/v1/admin/inventory/", inventory.InventoryListView.as_view(), name="inventory"),
    path("api/v1/admin/inventory/reconciliation/", inventory.ReconciliationView.as_view(), name="stock-reconciliation"),
    path("api/v1/admin/inventory/<int:pk>/units/", inventory.InventoryUnitsView.as_view(), name="inventory-units"),
    path("api/v1/admin/inventory/<int:pk>/movements/", inventory.InventoryMovementsView.as_view(), name="stock-movements"),
    path("api/v1/admin/inventory/<int:pk>/actions/", inventory.StockActionView.as_view(), name="stock-actions"),
    path("api/v1/admin/units/<int:pk>/", inventory.UnitDetailView.as_view(), name="unit-detail"),
    path("api/v1/admin/suppliers/", inventory.SupplierView.as_view(), name="suppliers"),
    path("api/v1/admin/suppliers/<int:pk>/", inventory.SupplierDetailView.as_view(), name="supplier-detail"),
    path("api/v1/admin/purchases/", inventory.PurchaseListView.as_view(), name="purchases"),
    path("api/v1/admin/purchases/<int:pk>/", inventory.PurchaseDetailView.as_view(), name="purchase-detail"),
    path("api/v1/admin/purchases/<int:pk>/receive/", inventory.PurchaseReceiveView.as_view(), name="receive-purchase"),
    path("api/v1/admin/purchases/<int:pk>/close/", inventory.PurchaseCloseView.as_view(), name="close-purchase"),
    path("api/v1/admin/adjustments/", inventory.AdjustmentListView.as_view(), name="stock-counts"),
    path("api/v1/admin/adjustments/<int:pk>/review/", inventory.AdjustmentReviewView.as_view(), name="review-stock-count"),
    path("api/v1/", include("operations.urls")),
    path("api/v1/", include("commerce.count_urls")),
    path("api/v1/", include("commerce.commerce_urls")),
    path("api/v1/", include("commerce.reconciliation_urls")),
]

if settings.DEBUG:
    urlpatterns.append(re_path(f"^{CATALOG_IMAGE_ROUTE}$", catalog_image, name="catalog-image"))
