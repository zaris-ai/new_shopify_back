"""
Admin interface for Customer models.
"""

from django.contrib import admin
from django.utils.html import format_html
from django.db.models import Count, Sum
from store.models import CustomerProfile, CustomerPurchaseHistory


class CustomerPurchaseHistoryInline(admin.TabularInline):
    """Inline display of purchase history."""

    model = CustomerPurchaseHistory
    extra = 0
    can_delete = False
    readonly_fields = [
        "order_number",
        "order_date",
        "order_total",
        "fulfillment_status",
        "is_cancelled",
        "is_refunded",
    ]
    fields = readonly_fields
    ordering = ["-order_date"]

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    """Admin interface for CustomerProfile with rich analytics display."""

    list_display = [
        "customer_info",
        "segment_badge",
        "rfm_metrics",
        "lifetime_value_display",
        "last_purchase",
        "actions_column",
    ]
    list_filter = [
        "customer_segment",
        "accepts_marketing",
        "is_active",
        ("last_order_date", admin.DateFieldListFilter),
        ("created_at", admin.DateFieldListFilter),
    ]
    search_fields = [
        "email",
        "first_name",
        "last_name",
        "shopify_customer_id",
    ]
    readonly_fields = [
        "customer_info_detail",
        "rfm_analysis",
        "behavior_metrics",
        "preferences_display",
        "shopify_link",
        "created_at",
        "updated_at",
    ]
    fieldsets = (
        (
            "Customer Information",
            {
                "fields": (
                    "shop",
                    "shopify_customer_id",
                    "email",
                    "first_name",
                    "last_name",
                    "customer_info_detail",
                )
            },
        ),
        (
            "RFM Analysis",
            {
                "fields": ("rfm_analysis", "customer_segment"),
                "description": "Recency, Frequency, Monetary value analysis",
            },
        ),
        (
            "Behavior Metrics",
            {"fields": ("behavior_metrics",), "classes": ("collapse",)},
        ),
        (
            "Preferences",
            {
                "fields": ("preferences_display", "discount_sensitivity", "tags"),
                "classes": ("collapse",),
            },
        ),
        ("Marketing", {"fields": ("accepts_marketing",)}),
        (
            "System",
            {
                "fields": ("is_active", "shopify_link", "created_at", "updated_at"),
                "classes": ("collapse",),
            },
        ),
    )
    inlines = [CustomerPurchaseHistoryInline]
    date_hierarchy = "last_order_date"

    def get_queryset(self, request):
        """Optimize queryset with aggregations."""
        qs = super().get_queryset(request)
        return qs.select_related("shop").annotate(purchase_count=Count("purchases"))

    def customer_info(self, obj):
        """Display customer name and email."""
        return format_html(
            "<strong>{}</strong><br/>" '<small style="color: #666;">{}</small>',
            obj.full_name,
            obj.email,
        )

    customer_info.short_description = "Customer"

    def segment_badge(self, obj):
        """Display customer segment with color coding."""
        colors = {
            "vip": "#8e44ad",
            "loyal": "#27ae60",
            "at_risk": "#e67e22",
            "new": "#3498db",
            "one_time": "#95a5a6",
            "churned": "#e74c3c",
        }
        return format_html(
            '<span style="background-color: {}; color: white; padding: 4px 8px; '
            'border-radius: 3px; font-size: 11px; font-weight: bold;">{}</span>',
            colors.get(obj.customer_segment, "#95a5a6"),
            obj.get_customer_segment_display(),
        )

    segment_badge.short_description = "Segment"

    def rfm_metrics(self, obj):
        """Display RFM (Recency, Frequency, Monetary) metrics."""
        return format_html(
            "<strong>R:</strong> {} days<br/>"
            "<strong>F:</strong> {} orders<br/>"
            "<strong>M:</strong> ${}",
            obj.days_since_last_purchase,
            obj.total_orders,
            round(obj.total_spent, 2),
        )

    rfm_metrics.short_description = "RFM"

    def lifetime_value_display(self, obj):
        """Display customer lifetime value."""
        clv = obj.lifetime_value
        color = "#27ae60" if clv > 1000 else "#3498db" if clv > 500 else "#95a5a6"
        return format_html(
            '<span style="color: {}; font-weight: bold; font-size: 14px;">${}</span><br/>'
            '<small style="color: #666;">AOV: ${}</small>',
            color,
            round(clv, 2),
            round(obj.average_order_value, 2),
        )

    lifetime_value_display.short_description = "CLV"

    def last_purchase(self, obj):
        """Display last purchase date."""
        if obj.last_order_date:
            return format_html(
                "<span>{}</span><br/>"
                '<small style="color: #666;">{} days ago</small>',
                obj.last_order_date.strftime("%Y-%m-%d"),
                obj.days_since_last_purchase,
            )
        return format_html('<span style="color: #999;">Never</span>')

    last_purchase.short_description = "Last Order"

    def actions_column(self, obj):
        """Display quick action links."""
        return format_html(
            '<a href="{}" target="_blank" style="color: #3498db;">View in Shopify</a>',
            obj.shopify_admin_url,
        )

    actions_column.short_description = "Actions"

    def customer_info_detail(self, obj):
        """Detailed customer information display."""
        return format_html(
            '<div style="font-family: monospace; padding: 10px; background: #f8f9fa; border-radius: 4px;">'
            "<strong>Name:</strong> {}<br/>"
            "<strong>Email:</strong> {}<br/>"
            "<strong>Shopify ID:</strong> {}<br/>"
            "<strong>Marketing:</strong> {}<br/>"
            "<strong>Tags:</strong> {}"
            "</div>",
            obj.full_name,
            obj.email,
            obj.shopify_customer_id,
            "✅ Yes" if obj.accepts_marketing else "❌ No",
            ", ".join(obj.tags) if obj.tags else "None",
        )

    customer_info_detail.short_description = "Customer Details"

    def rfm_analysis(self, obj):
        """RFM analysis display."""
        recency_color = (
            "#27ae60"
            if obj.days_since_last_purchase < 30
            else "#e67e22" if obj.days_since_last_purchase < 90 else "#e74c3c"
        )
        frequency_color = (
            "#27ae60"
            if obj.total_orders >= 10
            else "#3498db" if obj.total_orders >= 3 else "#95a5a6"
        )
        monetary_color = (
            "#27ae60"
            if obj.total_spent >= 1000
            else "#3498db" if obj.total_spent >= 500 else "#95a5a6"
        )

        return format_html(
            '<div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 15px; padding: 15px; '
            'background: #f8f9fa; border-radius: 4px;">'
            '<div style="text-align: center;">'
            '<div style="font-size: 12px; color: #666; margin-bottom: 5px;">RECENCY</div>'
            '<div style="font-size: 24px; font-weight: bold; color: {};">{}</div>'
            '<div style="font-size: 11px; color: #666;">days since last order</div>'
            "</div>"
            '<div style="text-align: center;">'
            '<div style="font-size: 12px; color: #666; margin-bottom: 5px;">FREQUENCY</div>'
            '<div style="font-size: 24px; font-weight: bold; color: {};">{}</div>'
            '<div style="font-size: 11px; color: #666;">total orders</div>'
            "</div>"
            '<div style="text-align: center;">'
            '<div style="font-size: 12px; color: #666; margin-bottom: 5px;">MONETARY</div>'
            '<div style="font-size: 24px; font-weight: bold; color: {};">${}</div>'
            '<div style="font-size: 11px; color: #666;">total spent</div>'
            "</div>"
            "</div>",
            recency_color,
            obj.days_since_last_purchase,
            frequency_color,
            obj.total_orders,
            monetary_color,
            round(obj.total_spent, 2),
        )

    rfm_analysis.short_description = "RFM Analysis"

    def behavior_metrics(self, obj):
        """Behavior metrics display."""
        return format_html(
            '<div style="padding: 10px; background: #f8f9fa; border-radius: 4px;">'
            "<strong>Purchase Frequency:</strong> {} orders/month<br/>"
            "<strong>Average Order Value:</strong> ${}<br/>"
            "<strong>Lifetime Value:</strong> ${}<br/>"
            "<strong>First Order:</strong> {}<br/>"
            "<strong>Total Purchases:</strong> {}"
            "</div>",
            round(obj.purchase_frequency, 2),
            round(obj.average_order_value, 2),
            round(obj.lifetime_value, 2),
            (
                obj.first_order_date.strftime("%Y-%m-%d")
                if obj.first_order_date
                else "N/A"
            ),
            obj.total_orders,
        )

    behavior_metrics.short_description = "Behavior Metrics"

    def preferences_display(self, obj):
        """Display customer preferences."""
        categories = (
            ", ".join(obj.preferred_categories)
            if obj.preferred_categories
            else "None learned yet"
        )
        price_range = obj.preferred_price_range
        price_text = (
            f"${price_range.get('min', 0)} - ${price_range.get('max', 0)}"
            if price_range
            else "Not determined"
        )

        return format_html(
            '<div style="padding: 10px; background: #f8f9fa; border-radius: 4px;">'
            "<strong>Preferred Categories:</strong> {}<br/>"
            "<strong>Price Range:</strong> {}<br/>"
            "<strong>Discount Sensitivity:</strong> {}/1.0 ({})"
            "</div>",
            categories,
            price_text,
            round(obj.discount_sensitivity, 2),
            (
                "High"
                if obj.discount_sensitivity > 0.7
                else "Medium" if obj.discount_sensitivity > 0.3 else "Low"
            ),
        )

    preferences_display.short_description = "Preferences"

    def shopify_link(self, obj):
        """Shopify admin link."""
        if obj.shopify_admin_url:
            return format_html(
                '<a href="{}" target="_blank" style="color: #3498db; font-weight: bold;">Open in Shopify Admin →</a>',
                obj.shopify_admin_url,
            )
        return "N/A"

    shopify_link.short_description = "Shopify Link"


@admin.register(CustomerPurchaseHistory)
class CustomerPurchaseHistoryAdmin(admin.ModelAdmin):
    """Admin interface for CustomerPurchaseHistory."""

    list_display = [
        "order_info",
        "customer_email",
        "order_total_display",
        "status_badges",
        "order_date",
    ]
    list_filter = [
        "fulfillment_status",
        "is_cancelled",
        "is_refunded",
        ("order_date", admin.DateFieldListFilter),
    ]
    search_fields = [
        "shopify_order_id",
        "order_number",
        "customer__email",
        "customer__first_name",
        "customer__last_name",
    ]
    readonly_fields = [
        "order_details",
        "products_display",
        "discount_info",
        "created_at",
        "updated_at",
    ]
    fieldsets = (
        (
            "Order Information",
            {
                "fields": (
                    "customer",
                    "shopify_order_id",
                    "order_number",
                    "order_date",
                    "order_details",
                )
            },
        ),
        ("Products", {"fields": ("products_display", "categories_purchased")}),
        ("Discount", {"fields": ("discount_info",)}),
        (
            "Status",
            {
                "fields": (
                    "fulfillment_status",
                    "fulfilled_at",
                    "is_cancelled",
                    "cancelled_at",
                    "is_refunded",
                    "refunded_at",
                )
            },
        ),
        (
            "System",
            {
                "fields": ("is_active", "created_at", "updated_at"),
                "classes": ("collapse",),
            },
        ),
    )
    date_hierarchy = "order_date"

    def get_queryset(self, request):
        """Optimize queryset."""
        return (
            super().get_queryset(request).select_related("customer", "customer__shop")
        )

    def order_info(self, obj):
        """Display order number and ID."""
        return format_html(
            "<strong>{}</strong><br/>" '<small style="color: #666;">{}</small>',
            obj.order_number or f"Order {obj.id}",
            obj.shopify_order_id,
        )

    order_info.short_description = "Order"

    def customer_email(self, obj):
        """Display customer email."""
        return format_html(
            '<a href="/admin/store/customerprofile/{}/change/">{}</a>',
            obj.customer.id,
            obj.customer.email,
        )

    customer_email.short_description = "Customer"

    def order_total_display(self, obj):
        """Display order total with discount."""
        if obj.discount_amount > 0:
            return format_html(
                '<strong style="color: #27ae60;">${}</strong><br/>'
                '<small style="color: #e67e22;">-${} ({}%)</small>',
                round(obj.order_total, 2),
                round(obj.discount_amount, 2),
                round(obj.discount_percentage, 1),
            )
        return format_html("<strong>${}</strong>", round(obj.order_total, 2))

    order_total_display.short_description = "Total"

    def status_badges(self, obj):
        """Display order status badges."""
        badges = []

        # Fulfillment status
        if obj.fulfillment_status == "fulfilled":
            badges.append(
                '<span style="background: #27ae60; color: white; padding: 2px 6px; '
                'border-radius: 3px; font-size: 10px;">✓ FULFILLED</span>'
            )
        elif obj.fulfillment_status == "partial":
            badges.append(
                '<span style="background: #f39c12; color: white; padding: 2px 6px; '
                'border-radius: 3px; font-size: 10px;">◐ PARTIAL</span>'
            )
        else:
            badges.append(
                '<span style="background: #95a5a6; color: white; padding: 2px 6px; '
                'border-radius: 3px; font-size: 10px;">○ PENDING</span>'
            )

        # Cancelled
        if obj.is_cancelled:
            badges.append(
                '<span style="background: #e74c3c; color: white; padding: 2px 6px; '
                'border-radius: 3px; font-size: 10px;">✗ CANCELLED</span>'
            )

        # Refunded
        if obj.is_refunded:
            badges.append(
                '<span style="background: #e67e22; color: white; padding: 2px 6px; '
                'border-radius: 3px; font-size: 10px;">↩ REFUNDED</span>'
            )

        return format_html("<br/>".join(badges))

    status_badges.short_description = "Status"

    def order_details(self, obj):
        """Display order details."""
        return format_html(
            '<div style="padding: 10px; background: #f8f9fa; border-radius: 4px;">'
            "<strong>Order Number:</strong> {}<br/>"
            "<strong>Order Date:</strong> {}<br/>"
            "<strong>Total:</strong> ${}<br/>"
            "<strong>Products:</strong> {} items<br/>"
            "<strong>Completed:</strong> {}"
            "</div>",
            obj.order_number or "N/A",
            obj.order_date.strftime("%Y-%m-%d %H:%M"),
            round(obj.order_total, 2),
            obj.product_count,
            "✅ Yes" if obj.is_completed else "❌ No",
        )

    order_details.short_description = "Order Details"

    def products_display(self, obj):
        """Display purchased products."""
        if not obj.products_purchased:
            return "No products data"

        products_html = []
        for product in obj.products_purchased:
            products_html.append(
                f"<li><strong>{product.get('title', 'Unknown')}</strong> - "
                f"${product.get('price', 0)} × {product.get('quantity', 1)}</li>"
            )

        return format_html(
            '<div style="padding: 10px; background: #f8f9fa; border-radius: 4px;">'
            '<ul style="margin: 0; padding-left: 20px;">{}</ul>'
            "</div>",
            format_html("".join(products_html)),
        )

    products_display.short_description = "Products"

    def discount_info(self, obj):
        """Display discount information."""
        if not obj.used_discount:
            return format_html('<span style="color: #999;">No discount applied</span>')

        return format_html(
            '<div style="padding: 10px; background: #fff3cd; border-radius: 4px; border-left: 3px solid #f39c12;">'
            "<strong>Code:</strong> {}<br/>"
            "<strong>Amount:</strong> ${}<br/>"
            "<strong>Percentage:</strong> {}%"
            "</div>",
            obj.discount_code_used,
            round(obj.discount_amount, 2),
            round(obj.discount_percentage, 1),
        )

    discount_info.short_description = "Discount Info"
