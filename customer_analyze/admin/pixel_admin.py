"""
Admin interface for pixel tracking models.
"""

from django.contrib import admin
from django.utils.html import format_html
from django.db.models import Count, Avg
from django.urls import reverse
from django.utils.safestring import mark_safe
from customer_analyze.models import (
    CustomerSession,
    PixelEvent,
    ProductInteraction,
    RealTimeBundleRecommendation,
)


@admin.register(CustomerSession)
class CustomerSessionAdmin(admin.ModelAdmin):
    """Admin interface for customer sessions with rich analytics."""

    list_display = [
        "session_preview",
        "customer_info",
        "segment_badge",
        "intent_badge",
        "activity_metrics",
        "cart_value",
        "status_badge",
        "duration_display",
        "last_activity",
    ]

    list_filter = [
        "customer_segment",
        "is_active",
        "abandoned_cart",
        "device_type",
        "started_at",
    ]

    search_fields = [
        "session_id",
        "customer_email",
        "customer_id",
    ]

    readonly_fields = [
        "session_id",
        "started_at",
        "last_activity",
        "session_duration",
        "intent_score",
        "customer_segment",
        "journey_visualization",
        "behavior_summary",
        "event_timeline",
    ]

    fieldsets = (
        (
            "Session Info",
            {
                "fields": (
                    "shop",
                    "session_id",
                    "customer_id",
                    "customer_email",
                    "started_at",
                    "last_activity",
                    "is_active",
                    "session_duration",
                )
            },
        ),
        (
            "Behavior Metrics",
            {
                "fields": (
                    "page_views",
                    "products_viewed",
                    "cart_items",
                    "total_cart_value",
                    "abandoned_cart",
                )
            },
        ),
        (
            "Intent & Segmentation",
            {
                "fields": (
                    "customer_segment",
                    "intent_score",
                    "behavior_summary",
                )
            },
        ),
        (
            "Journey Tracking",
            {
                "fields": (
                    "journey_visualization",
                    "exit_page",
                    "avg_time_per_page",
                    "search_queries",
                    "collections_browsed",
                )
            },
        ),
        (
            "Device & Source",
            {
                "fields": (
                    "device_type",
                    "user_agent",
                    "referrer",
                    "utm_source",
                    "utm_campaign",
                ),
                "classes": ("collapse",),
            },
        ),
        ("Events", {"fields": ("event_timeline",)}),
    )

    def session_preview(self, obj):
        """Display shortened session ID."""
        return format_html(
            '<code style="font-size: 11px;">{}</code>', obj.session_id[:12]
        )

    session_preview.short_description = "Session"

    def customer_info(self, obj):
        """Display customer email or anonymous."""
        if obj.customer_email:
            return format_html(
                "<strong>{}</strong><br><small>ID: {}</small>",
                obj.customer_email,
                obj.customer_id or "N/A",
            )
        return format_html('<em style="color: #999;">Anonymous</em>')

    customer_info.short_description = "Customer"

    def segment_badge(self, obj):
        """Display customer segment with color coding."""
        colors = {
            "high_intent": "#10b981",
            "cart_abandoner": "#f59e0b",
            "power_user": "#8b5cf6",
            "window_shopper": "#3b82f6",
            "first_visit": "#6b7280",
            "returning": "#06b6d4",
        }
        color = colors.get(obj.customer_segment, "#6b7280")
        label = dict(CustomerSession.SEGMENT_CHOICES).get(
            obj.customer_segment, obj.customer_segment
        )

        return format_html(
            '<span style="background-color: {}; color: white; '
            "padding: 3px 8px; border-radius: 3px; font-size: 11px; "
            'font-weight: 500;">{}</span>',
            color,
            label,
        )

    segment_badge.short_description = "Segment"

    def intent_badge(self, obj):
        """Display intent score with color."""
        score = int(obj.intent_score)
        if score >= 70:
            color = "#10b981"
        elif score >= 40:
            color = "#f59e0b"
        else:
            color = "#ef4444"

        return format_html(
            '<div style="text-align: center;">'
            '<strong style="color: {}; font-size: 16px;">{}</strong>'
            '<br><small style="color: #999;">intent</small></div>',
            color,
            score,
        )

    intent_badge.short_description = "Intent Score"

    def activity_metrics(self, obj):
        """Display activity summary."""
        return format_html(
            '<div style="font-size: 11px; line-height: 1.6;">'
            "📄 {} pages<br>"
            "👁 {} products<br>"
            "🔍 {} searches</div>",
            obj.page_views,
            len(obj.products_viewed),
            len(obj.search_queries),
        )

    activity_metrics.short_description = "Activity"

    def cart_value(self, obj):
        """Display cart value and items."""
        if obj.total_cart_value > 0:
            cart_value_str = f"${obj.total_cart_value:.2f}"
            return format_html(
                '<strong style="color: #10b981;">{}</strong><br>'
                "<small>{} items</small>",
                cart_value_str,
                len(obj.cart_items),
            )
        return format_html('<span style="color: #999;">Empty</span>')

    cart_value.short_description = "Cart"

    def status_badge(self, obj):
        """Display session status."""
        if obj.is_active:
            return format_html(
                '<span style="color: #10b981; font-weight: 500;">● Active</span>'
            )
        elif obj.abandoned_cart:
            return format_html(
                '<span style="color: #f59e0b; font-weight: 500;">⚠ Abandoned</span>'
            )
        else:
            return format_html('<span style="color: #6b7280;">○ Ended</span>')

    status_badge.short_description = "Status"

    def duration_display(self, obj):
        """Display session duration."""
        if obj.session_duration > 0:
            minutes = obj.session_duration // 60
            seconds = obj.session_duration % 60
            return f"{minutes}m {seconds}s"
        return "—"

    duration_display.short_description = "Duration"

    def journey_visualization(self, obj):
        """Display journey path as timeline."""
        if not obj.journey_path:
            return format_html('<em style="color: #999;">No journey data</em>')

        html_parts = ['<div style="font-size: 12px; line-height: 2;">']
        for i, step in enumerate(obj.journey_path[:10]):
            url = step.get("url", "Unknown")
            duration = step.get("duration_seconds", 0)

            html_parts.append(
                f'<div style="margin-bottom: 8px;">'
                f"<strong>{i+1}.</strong> "
                f'<code style="background: #f3f4f6; padding: 2px 6px; '
                f'border-radius: 3px;">{url[:50]}</code> '
                f'<small style="color: #999;">({duration}s)</small>'
                f"</div>"
            )

        if len(obj.journey_path) > 10:
            html_parts.append(
                f'<div style="color: #999; margin-top: 8px;">'
                f"... and {len(obj.journey_path) - 10} more steps</div>"
            )

        html_parts.append("</div>")
        return format_html("".join(html_parts))

    journey_visualization.short_description = "Journey Path"

    def behavior_summary(self, obj):
        """Display behavior summary card."""
        intent = obj.calculate_intent_score()
        cart_value_str = f"${obj.total_cart_value:.2f}"

        return format_html(
            '<div style="background: #f9fafb; padding: 12px; '
            'border-radius: 6px; font-size: 12px;">'
            '<h4 style="margin: 0 0 8px 0;">Behavior Summary</h4>'
            '<table style="width: 100%;">'
            "<tr><td><strong>Intent Score:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Page Views:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Products Viewed:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Cart Items:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Cart Value:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Searches:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Collections:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Avg Time/Page:</strong></td><td>{}s</td></tr>"
            "</table></div>",
            intent,
            obj.page_views,
            len(obj.products_viewed),
            len(obj.cart_items),
            cart_value_str,
            len(obj.search_queries),
            len(obj.collections_browsed),
            obj.avg_time_per_page,
        )

    behavior_summary.short_description = "Summary"

    def event_timeline(self, obj):
        """Display recent events."""
        events = obj.events.all()[:20]

        if not events:
            return format_html('<em style="color: #999;">No events yet</em>')

        html_parts = [
            '<div style="font-size: 12px; max-height: 400px; overflow-y: auto;">'
        ]

        for event in events:
            icon = {
                "page_view": "📄",
                "product_view": "👁",
                "collection_view": "📁",
                "search": "🔍",
                "add_to_cart": "🛒",
                "remove_from_cart": "❌",
                "checkout_started": "💳",
                "checkout_completed": "✅",
                "payment_info_submitted": "💰",
            }.get(event.event_type, "•")

            html_parts.append(
                f'<div style="padding: 6px; border-bottom: 1px solid #e5e7eb;">'
                f"{icon} <strong>{event.get_event_type_display()}</strong> "
                f'<small style="color: #999;">'
                f'{event.timestamp.strftime("%H:%M:%S")}</small>'
            )

            if event.product_title:
                html_parts.append(f"<br><small>{event.product_title}</small>")

            html_parts.append("</div>")

        html_parts.append("</div>")
        return format_html("".join(html_parts))

    event_timeline.short_description = "Recent Events"

    actions = ["mark_sessions_inactive", "calculate_intent_scores"]

    def mark_sessions_inactive(self, request, queryset):
        """Mark selected sessions as inactive."""
        count = 0
        for session in queryset:
            session.mark_inactive()
            count += 1

        self.message_user(request, f"{count} session(s) marked as inactive.")

    mark_sessions_inactive.short_description = "Mark as inactive"

    def calculate_intent_scores(self, request, queryset):
        """Recalculate intent scores for selected sessions."""
        count = 0
        for session in queryset:
            session.update_segment()
            count += 1

        self.message_user(request, f"Updated intent scores for {count} session(s).")

    calculate_intent_scores.short_description = "Recalculate intent scores"


@admin.register(PixelEvent)
class PixelEventAdmin(admin.ModelAdmin):
    """Admin interface for pixel events."""

    list_display = [
        "event_icon",
        "event_type",
        "session_link",
        "product_info",
        "cart_info",
        "timestamp",
    ]

    list_filter = [
        "event_type",
        "timestamp",
    ]

    search_fields = [
        "session__session_id",
        "session__customer_email",
        "product_id",
        "product_title",
        "search_query",
    ]

    readonly_fields = [
        "session",
        "event_type",
        "timestamp",
        "product_id",
        "product_title",
        "product_price",
        "variant_id",
        "collection_id",
        "collection_title",
        "search_query",
        "cart_total",
        "cart_item_count",
        "checkout_token",
        "order_id",
        "raw_data_display",
    ]

    fieldsets = (
        (
            "Event Info",
            {
                "fields": (
                    "session",
                    "event_type",
                    "timestamp",
                )
            },
        ),
        (
            "Product Data",
            {
                "fields": (
                    "product_id",
                    "product_title",
                    "product_price",
                    "variant_id",
                )
            },
        ),
        (
            "Collection Data",
            {
                "fields": (
                    "collection_id",
                    "collection_title",
                )
            },
        ),
        ("Search Data", {"fields": ("search_query",)}),
        (
            "Cart Data",
            {
                "fields": (
                    "cart_total",
                    "cart_item_count",
                )
            },
        ),
        (
            "Checkout Data",
            {
                "fields": (
                    "checkout_token",
                    "order_id",
                )
            },
        ),
        ("Raw Data", {"fields": ("raw_data_display",), "classes": ("collapse",)}),
    )

    def event_icon(self, obj):
        """Display event icon."""
        icons = {
            "page_view": "📄",
            "product_view": "👁",
            "collection_view": "📁",
            "search": "🔍",
            "add_to_cart": "🛒",
            "remove_from_cart": "❌",
            "checkout_started": "💳",
            "checkout_completed": "✅",
            "payment_info_submitted": "💰",
        }
        return icons.get(obj.event_type, "•")

    event_icon.short_description = ""

    def session_link(self, obj):
        """Link to session."""
        url = reverse(
            "admin:customer_analyze_customersession_change", args=[obj.session.id]
        )
        return format_html('<a href="{}">{}</a>', url, obj.session.session_id[:12])

    session_link.short_description = "Session"

    def product_info(self, obj):
        """Display product information."""
        if obj.product_title:
            price = f" - ${obj.product_price}" if obj.product_price else ""
            return format_html("<strong>{}</strong>{}", obj.product_title[:40], price)
        return "—"

    product_info.short_description = "Product"

    def cart_info(self, obj):
        """Display cart information."""
        if obj.cart_total:
            cart_total_str = f"${obj.cart_total:.2f}"
            return format_html(
                "{} ({} items)", cart_total_str, obj.cart_item_count or 0
            )
        return "—"

    cart_info.short_description = "Cart"

    def raw_data_display(self, obj):
        """Display raw data as formatted JSON."""
        if obj.raw_data:
            import json

            formatted = json.dumps(obj.raw_data, indent=2)
            return format_html("<pre>{}</pre>", formatted)
        return "—"

    raw_data_display.short_description = "Raw Data"


@admin.register(ProductInteraction)
class ProductInteractionAdmin(admin.ModelAdmin):
    """Admin interface for product interactions."""

    list_display = [
        "product_title",
        "shop",
        "funnel_metrics",
        "conversion_badges",
        "interaction_counts",
        "avg_time_display",
        "last_updated",
    ]

    list_filter = [
        "shop",
        "last_updated",
    ]

    search_fields = [
        "product_id",
        "product_title",
    ]

    readonly_fields = [
        "product_id",
        "view_count",
        "add_to_cart_count",
        "purchase_count",
        "view_to_cart_rate",
        "cart_to_purchase_rate",
        "overall_conversion_rate",
        "avg_time_on_page",
        "last_updated",
        "conversion_funnel",
        "bundle_recommendations",
    ]

    fieldsets = (
        (
            "Product Info",
            {
                "fields": (
                    "shop",
                    "product_id",
                    "product_title",
                )
            },
        ),
        (
            "Interaction Counts",
            {
                "fields": (
                    "view_count",
                    "add_to_cart_count",
                    "purchase_count",
                    "avg_time_on_page",
                )
            },
        ),
        (
            "Conversion Metrics",
            {
                "fields": (
                    "view_to_cart_rate",
                    "cart_to_purchase_rate",
                    "overall_conversion_rate",
                    "conversion_funnel",
                )
            },
        ),
        (
            "Co-Purchase Patterns",
            {
                "fields": (
                    "frequently_bought_together",
                    "frequently_viewed_together",
                    "bundle_recommendations",
                )
            },
        ),
    )

    def funnel_metrics(self, obj):
        """Display conversion funnel."""
        return format_html(
            '<div style="font-size: 11px; line-height: 1.6;">'
            "👁 {} views<br>"
            "🛒 {} adds<br>"
            "✅ {} purchases</div>",
            obj.view_count,
            obj.add_to_cart_count,
            obj.purchase_count,
        )

    funnel_metrics.short_description = "Funnel"

    def conversion_badges(self, obj):
        """Display conversion rates."""

        def get_color(rate):
            if rate >= 0.1:
                return "#10b981"
            elif rate >= 0.05:
                return "#f59e0b"
            else:
                return "#ef4444"

        view_to_cart_pct = f"{obj.view_to_cart_rate:.1%}"
        cart_to_purchase_pct = f"{obj.cart_to_purchase_rate:.1%}"
        overall_pct = f"{obj.overall_conversion_rate:.1%}"

        return format_html(
            '<div style="font-size: 11px; line-height: 1.8;">'
            "<div><strong>View→Cart:</strong> "
            '<span style="color: {};">{}</span></div>'
            "<div><strong>Cart→Buy:</strong> "
            '<span style="color: {};">{}</span></div>'
            "<div><strong>Overall:</strong> "
            '<span style="color: {}; font-weight: 600;">{}</span></div>'
            "</div>",
            get_color(obj.view_to_cart_rate),
            view_to_cart_pct,
            get_color(obj.cart_to_purchase_rate),
            cart_to_purchase_pct,
            get_color(obj.overall_conversion_rate),
            overall_pct,
        )

    conversion_badges.short_description = "Conversion Rates"

    def interaction_counts(self, obj):
        """Display interaction counts as progress bars."""
        max_val = max(obj.view_count, 100)

        def bar(count, color):
            width = (count / max_val * 100) if max_val > 0 else 0
            return (
                f'<div style="background: #e5e7eb; border-radius: 3px; '
                f'height: 6px; margin: 2px 0;">'
                f'<div style="background: {color}; width: {width}%; '
                f'height: 100%; border-radius: 3px;"></div></div>'
            )

        return format_html(
            '<div style="width: 100px;">' "{}" "{}" "{}" "</div>",
            mark_safe(bar(obj.view_count, "#3b82f6")),
            mark_safe(bar(obj.add_to_cart_count, "#f59e0b")),
            mark_safe(bar(obj.purchase_count, "#10b981")),
        )

    interaction_counts.short_description = "Activity"

    def avg_time_display(self, obj):
        """Display average time on page."""
        if obj.avg_time_on_page > 0:
            return f"{obj.avg_time_on_page}s"
        return "—"

    avg_time_display.short_description = "Avg Time"

    def conversion_funnel(self, obj):
        """Display conversion funnel visualization."""
        view_to_cart_pct = f"{obj.view_to_cart_rate:.1%}"
        overall_pct1 = f"{obj.overall_conversion_rate:.1%}"
        overall_pct2 = f"{obj.overall_conversion_rate:.1%}"

        return format_html(
            '<div style="background: #f9fafb; padding: 12px; '
            'border-radius: 6px; font-size: 12px;">'
            '<h4 style="margin: 0 0 12px 0;">Conversion Funnel</h4>'
            '<div style="margin-bottom: 8px;">'
            "<strong>Views:</strong> {} (100%)</div>"
            '<div style="margin-bottom: 8px;">'
            "<strong>Add to Cart:</strong> {} ({})</div>"
            '<div style="margin-bottom: 8px;">'
            "<strong>Purchases:</strong> {} ({})</div>"
            '<hr style="margin: 12px 0;">'
            "<div><strong>Overall Conversion:</strong> "
            '<span style="color: #10b981; font-size: 16px; font-weight: 600;">'
            "{}</span></div>"
            "</div>",
            obj.view_count,
            obj.add_to_cart_count,
            view_to_cart_pct,
            obj.purchase_count,
            overall_pct1,
            overall_pct2,
        )

    conversion_funnel.short_description = "Funnel"

    def bundle_recommendations(self, obj):
        """Display bundle recommendations."""
        html_parts = ['<div style="font-size: 12px;">']

        if obj.frequently_bought_together:
            html_parts.append("<h4>Frequently Bought Together:</h4><ul>")
            for item in obj.frequently_bought_together[:5]:
                html_parts.append(
                    f'<li>{item.get("title", "Unknown")} '
                    f'(×{item.get("count", 0)})</li>'
                )
            html_parts.append("</ul>")

        if obj.frequently_viewed_together:
            html_parts.append("<h4>Frequently Viewed Together:</h4><ul>")
            for item in obj.frequently_viewed_together[:5]:
                html_parts.append(f"<li>{item}</li>")
            html_parts.append("</ul>")

        if not obj.frequently_bought_together and not obj.frequently_viewed_together:
            html_parts.append('<em style="color: #999;">No patterns yet</em>')

        html_parts.append("</div>")
        return format_html("".join(html_parts))

    bundle_recommendations.short_description = "Bundle Data"

    actions = ["recalculate_metrics"]

    def recalculate_metrics(self, request, queryset):
        """Recalculate conversion metrics."""
        count = 0
        for interaction in queryset:
            interaction.update_metrics()
            count += 1

        self.message_user(request, f"Recalculated metrics for {count} product(s).")

    recalculate_metrics.short_description = "Recalculate conversion metrics"


@admin.register(RealTimeBundleRecommendation)
class RealTimeBundleRecommendationAdmin(admin.ModelAdmin):
    """Admin interface for bundle recommendations."""

    list_display = [
        "trigger_product_title",
        "session_link",
        "confidence_badge",
        "bundle_value_display",
        "performance_badges",
        "algorithm_used",
        "created_at",
    ]

    list_filter = [
        "was_shown",
        "was_clicked",
        "was_accepted",
        "algorithm_used",
        "created_at",
    ]

    search_fields = [
        "trigger_product_title",
        "trigger_product_id",
        "session__session_id",
    ]

    readonly_fields = [
        "shop",
        "session",
        "trigger_product_id",
        "trigger_product_title",
        "recommended_products",
        "bundle_discount_percent",
        "estimated_bundle_value",
        "estimated_savings",
        "confidence_score",
        "algorithm_used",
        "was_shown",
        "shown_at",
        "was_clicked",
        "was_accepted",
        "accepted_at",
        "created_at",
        "recommendation_details",
        "performance_summary",
    ]

    fieldsets = (
        (
            "Bundle Info",
            {
                "fields": (
                    "shop",
                    "session",
                    "trigger_product_id",
                    "trigger_product_title",
                    "algorithm_used",
                    "confidence_score",
                )
            },
        ),
        (
            "Recommendations",
            {
                "fields": (
                    "recommendation_details",
                    "bundle_discount_percent",
                    "estimated_bundle_value",
                    "estimated_savings",
                )
            },
        ),
        (
            "Performance",
            {
                "fields": (
                    "performance_summary",
                    "was_shown",
                    "shown_at",
                    "was_clicked",
                    "was_accepted",
                    "accepted_at",
                )
            },
        ),
    )

    def session_link(self, obj):
        """Link to session."""
        url = reverse(
            "admin:customer_analyze_customersession_change", args=[obj.session.id]
        )
        return format_html('<a href="{}">{}</a>', url, obj.session.session_id[:12])

    session_link.short_description = "Session"

    def confidence_badge(self, obj):
        """Display confidence score."""
        confidence = obj.confidence_score * 100

        if confidence >= 70:
            color = "#10b981"
        elif confidence >= 50:
            color = "#f59e0b"
        else:
            color = "#ef4444"

        confidence_text = f"{confidence:.0f}%"

        return format_html(
            '<span style="background: {}; color: white; padding: 3px 8px; '
            'border-radius: 3px; font-weight: 500;">{}</span>',
            color,
            confidence_text,
        )

    confidence_badge.short_description = "Confidence"

    def bundle_value_display(self, obj):
        """Display bundle value and savings."""
        bundle_value_str = f"${obj.estimated_bundle_value:.2f}"
        savings_str = f"${obj.estimated_savings:.2f}"

        return format_html(
            '<div style="font-size: 11px; line-height: 1.6;">'
            "<strong>{}</strong><br>"
            '<small style="color: #10b981;">Save {}</small></div>',
            bundle_value_str,
            savings_str,
        )

    bundle_value_display.short_description = "Bundle Value"

    def performance_badges(self, obj):
        """Display performance status."""
        badges = []

        if obj.was_shown:
            badges.append("👁 Shown")
        if obj.was_clicked:
            badges.append("🖱 Clicked")
        if obj.was_accepted:
            badges.append("✅ Accepted")

        if not badges:
            badges.append("⏳ Pending")

        return format_html(
            '<div style="font-size: 11px;">{}</div>', "<br>".join(badges)
        )

    performance_badges.short_description = "Performance"

    def recommendation_details(self, obj):
        """Display recommended products."""
        if not obj.recommended_products:
            return format_html('<em style="color: #999;">No recommendations</em>')

        html_parts = [
            '<div style="font-size: 12px; background: #f9fafb; '
            'padding: 12px; border-radius: 6px;">'
            '<h4 style="margin: 0 0 8px 0;">Recommended Products:</h4>'
            '<ul style="margin: 0; padding-left: 20px;">'
        ]

        for product in obj.recommended_products:
            conf_score = product.get("confidence_score", 0)
            conf_pct = f"{conf_score:.0%}"
            html_parts.append(
                f'<li><strong>{product.get("title", "Unknown")}</strong> - '
                f'${product.get("price", 0)}<br>'
                f'<small style="color: #666;">Confidence: '
                f"{conf_pct} | "
                f'Reason: {product.get("reason", "N/A")}</small></li>'
            )

        html_parts.append("</ul></div>")
        return format_html("".join(html_parts))

    recommendation_details.short_description = "Products"

    def performance_summary(self, obj):
        """Display performance summary."""
        return format_html(
            '<div style="background: #f9fafb; padding: 12px; '
            'border-radius: 6px; font-size: 12px;">'
            '<h4 style="margin: 0 0 8px 0;">Performance Summary</h4>'
            '<table style="width: 100%;">'
            "<tr><td><strong>Shown:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Shown At:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Clicked:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Accepted:</strong></td><td>{}</td></tr>"
            "<tr><td><strong>Accepted At:</strong></td><td>{}</td></tr>"
            "</table></div>",
            "✅ Yes" if obj.was_shown else "❌ No",
            obj.shown_at.strftime("%Y-%m-%d %H:%M:%S") if obj.shown_at else "N/A",
            "✅ Yes" if obj.was_clicked else "❌ No",
            "✅ Yes" if obj.was_accepted else "❌ No",
            obj.accepted_at.strftime("%Y-%m-%d %H:%M:%S") if obj.accepted_at else "N/A",
        )

    performance_summary.short_description = "Summary"
