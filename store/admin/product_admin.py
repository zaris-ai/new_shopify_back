"""
Admin configuration for Product models.
"""

from django.contrib import admin
from django.utils.html import format_html
from django.urls import reverse
from django.db.models import F, Q
from ..models import ProductSnapshot


@admin.register(ProductSnapshot)
class ProductSnapshotAdmin(admin.ModelAdmin):
    """Admin interface for ProductSnapshot model."""

    list_display = [
        "product_thumbnail",
        "title_display",
        "shop",
        "price_display",
        "status_display",
        "inventory_display",
        "analytics_summary",
        "conversion_display",
        "is_active",
        "last_synced_at",
    ]

    list_filter = [
        "shop",
        "status",
        "is_active",
        "product_type",
        "vendor",
        "created_at",
        "last_synced_at",
    ]

    search_fields = [
        "title",
        "shopify_product_id",
        "sku",
        "vendor",
        "handle",
    ]

    readonly_fields = [
        "shopify_product_id",
        "created_at",
        "updated_at",
        "last_synced_at",
        "shopify_link",
        "analytics_details",
        "revenue_details",
    ]

    list_per_page = 50
    date_hierarchy = "created_at"

    fieldsets = (
        (
            "Product Information",
            {
                "fields": (
                    "shop",
                    "shopify_product_id",
                    "shopify_link",
                    "title",
                    "handle",
                    "sku",
                    "status",
                    "published_at",
                )
            },
        ),
        (
            "Pricing & Inventory",
            {
                "fields": (
                    "price",
                    "compare_at_price",
                    "inventory_quantity",
                )
            },
        ),
        (
            "Classification",
            {
                "fields": (
                    "vendor",
                    "product_type",
                    "tags",
                    "variants_count",
                )
            },
        ),
        ("Media", {"fields": ("image_url",)}),
        (
            "Analytics",
            {
                "fields": (
                    "analytics_details",
                    "revenue_details",
                ),
                "classes": ("collapse",),
            },
        ),
        (
            "Metadata",
            {
                "fields": ("metadata",),
                "classes": ("collapse",),
            },
        ),
        (
            "Status & Sync",
            {
                "fields": (
                    "is_active",
                    "created_at",
                    "updated_at",
                    "last_synced_at",
                )
            },
        ),
    )

    actions = [
        "activate_products",
        "deactivate_products",
        "mark_as_low_stock",
    ]

    def get_queryset(self, request):
        """Optimize queryset with select_related."""
        qs = super().get_queryset(request)
        return qs.select_related("shop")

    def product_thumbnail(self, obj):
        """Display product thumbnail."""
        if obj.image_url:
            return format_html(
                '<img src="{}" style="width: 50px; height: 50px; object-fit: cover; border-radius: 4px;" />',
                obj.image_url,
            )
        return format_html(
            '<div style="width: 50px; height: 50px; background: #f0f0f0; border-radius: 4px;"></div>'
        )

    product_thumbnail.short_description = "Image"

    def title_display(self, obj):
        """Display title with link to change page."""
        return format_html(
            '<strong>{}</strong><br/><small style="color: #666;">ID: {}</small>',
            obj.title[:50] + "..." if len(obj.title) > 50 else obj.title,
            obj.shopify_product_id,
        )

    title_display.short_description = "Product"

    def price_display(self, obj):
        """Display price with discount indicator."""
        if obj.has_discount:
            return format_html(
                '<span style="color: #e74c3c; font-weight: bold;">${}</span><br/>'
                '<small style="text-decoration: line-through; color: #999;">${}</small><br/>'
                '<small style="color: #27ae60;">-{}%</small>',
                obj.price,
                obj.compare_at_price,
                int(obj.discount_percentage),
            )
        return format_html('<span style="font-weight: bold;">${}</span>', obj.price)

    price_display.short_description = "Price"

    def status_display(self, obj):
        """Display status with color coding."""
        colors = {
            "active": "#27ae60",
            "draft": "#f39c12",
            "archived": "#95a5a6",
        }
        return format_html(
            '<span style="color: {}; font-weight: bold;">⬤</span> {}',
            colors.get(obj.status, "#000"),
            obj.get_status_display(),
        )

    status_display.short_description = "Status"

    def inventory_display(self, obj):
        """Display inventory with stock level indicators."""
        if obj.inventory_quantity is None:
            return format_html('<span style="color: #95a5a6;">—</span>')

        if obj.is_out_of_stock:
            return format_html(
                '<span style="color: #e74c3c; font-weight: bold;">⚠️ Out of Stock</span>'
            )
        elif obj.is_low_stock:
            return format_html(
                '<span style="color: #f39c12; font-weight: bold;">⚠️ {}</span>',
                obj.inventory_quantity,
            )
        return format_html(
            '<span style="color: #27ae60; font-weight: bold;">{}</span>',
            obj.inventory_quantity,
        )

    inventory_display.short_description = "Inventory"

    def analytics_summary(self, obj):
        """Display analytics summary."""
        return format_html(
            '<div style="font-size: 11px;">' "👁️ {} | 🛒 {} | 💰 {}" "</div>",
            obj.views_count,
            obj.add_to_cart_count,
            obj.purchase_count,
        )

    analytics_summary.short_description = "Analytics"

    def conversion_display(self, obj):
        """Display conversion rates."""
        return format_html(
            '<div style="font-size: 11px;">' "Conv: {}%<br/>" "Cart: {}%" "</div>",
            round(obj.conversion_rate, 1),
            round(obj.cart_conversion_rate, 1),
        )

    conversion_display.short_description = "Conversion"

    def shopify_link(self, obj):
        """Display link to Shopify admin."""
        url = obj.shopify_admin_url
        if url:
            return format_html(
                '<a href="{}" target="_blank" style="text-decoration: none;">'
                "🔗 View in Shopify Admin"
                "</a>",
                url,
            )
        return "—"

    shopify_link.short_description = "Shopify Link"

    def analytics_details(self, obj):
        """Display detailed analytics."""
        return format_html(
            '<table style="width: 100%; font-size: 12px;">'
            "<tr><td><strong>Views:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Add to Cart:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Purchases:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Conversion Rate:</strong></td><td>{}%</td></tr>"
            "<tr><td><strong>Cart Conversion:</strong></td><td>{}%</td></tr>"
            "<tr><td><strong>Cart Abandonment:</strong></td><td>{}%</td></tr>"
            "</table>",
            obj.views_count,
            obj.add_to_cart_count,
            obj.purchase_count,
            round(obj.conversion_rate, 2),
            round(obj.cart_conversion_rate, 2),
            round(obj.cart_abandonment_rate, 2),
        )

    analytics_details.short_description = "Analytics Details"

    def revenue_details(self, obj):
        """Display revenue details."""
        compare_price = (
            "${}".format(round(float(obj.compare_at_price), 2))
            if obj.compare_at_price
            else "—"
        )
        return format_html(
            '<table style="width: 100%; font-size: 12px;">'
            "<tr><td><strong>Total Revenue:</strong></td><td>${}</td></tr>"
            "<tr><td><strong>Average Order Value:</strong></td><td>${}</td></tr>"
            "<tr><td><strong>Current Price:</strong></td><td>${}</td></tr>"
            "<tr><td><strong>Compare At Price:</strong></td><td>{}</td></tr>"
            "</table>",
            round(float(obj.revenue), 2),
            round(obj.average_order_value, 2),
            round(float(obj.price), 2),
            compare_price,
        )

    revenue_details.short_description = "Revenue Details"

    # Admin Actions
    def activate_products(self, request, queryset):
        """Activate selected products."""
        updated = queryset.update(is_active=True)
        self.message_user(request, f"{updated} products activated successfully.")

    activate_products.short_description = "Activate selected products"

    def deactivate_products(self, request, queryset):
        """Deactivate selected products."""
        updated = queryset.update(is_active=False)
        self.message_user(request, f"{updated} products deactivated successfully.")

    deactivate_products.short_description = "Deactivate selected products"

    def mark_as_low_stock(self, request, queryset):
        """Show low stock products."""
        low_stock = queryset.filter(
            Q(inventory_quantity__lt=10) & Q(inventory_quantity__gt=0)
        )
        count = low_stock.count()
        self.message_user(
            request,
            f"Found {count} products with low stock (< 10 items).",
            level="warning" if count > 0 else "info",
        )

    mark_as_low_stock.short_description = "Check low stock products"
