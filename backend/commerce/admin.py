from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (
    AuditEvent, Brand, Category, DeviceIdentifier, DeviceUnit, Inventory, Location, Order, OrderLine, PaymentAttempt,
    PaymentEvent, Product, PurchaseOrder, PurchaseReceipt, RefundRecord, ReturnRecord, SerializedStockCount, StockAdjustment, StockMovement,
    Supplier, User, Variant, WarrantyRecord,
)


@admin.register(User)
class CommerceUserAdmin(UserAdmin):
    fieldsets = [*UserAdmin.fieldsets, ("Commerce", {"fields": ("role", "permissions", "language", "phone")})]
    add_fieldsets = [*UserAdmin.add_fieldsets, ("Commerce", {"fields": ("role", "language")})]
    list_display = ["username", "email", "role", "is_active", "is_staff"]
    list_filter = ["role", *UserAdmin.list_filter]


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Product)
class ProductAdmin(ReadOnlyAdmin):
    list_display = ["title", "brand", "category", "published"]
    list_filter = ["brand", "category", "published"]
    search_fields = ["title", "slug", "variants__sku"]


@admin.register(Inventory)
class InventoryAdmin(ReadOnlyAdmin):
    list_display = ["variant", "location", "on_hand", "reserved", "available"]
    search_fields = ["variant__sku", "variant__product__title"]


@admin.register(Order)
class OrderAdmin(ReadOnlyAdmin):
    list_display = ["number", "channel", "status", "payment_status", "currency", "total", "created_at"]
    search_fields = ["number"]
    list_filter = ["channel", "status", "payment_status"]


admin.site.site_header = "SMCS operations console"
admin.site.register(
    [AuditEvent, Brand, Category, DeviceIdentifier, DeviceUnit, Location, OrderLine, PaymentAttempt, PaymentEvent,
     PurchaseOrder, PurchaseReceipt, RefundRecord, ReturnRecord, SerializedStockCount, StockAdjustment, StockMovement, Supplier, Variant,
     WarrantyRecord],
    ReadOnlyAdmin,
)
