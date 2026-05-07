"""
Sales Analytics Service - Calculate sales-related metrics using existing models.
"""

from django.db.models import Sum, Count, Avg, Q, F, FloatField
from django.db.models.functions import TruncDay, TruncWeek, TruncMonth
from django.utils import timezone
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Any, Optional

from store.models import CustomerPurchaseHistory, CustomerProfile
from customer_analyze.models import CustomerSession, PixelEvent


class SalesAnalyticsService:
    """Service for calculating sales analytics metrics."""

    @staticmethod
    def get_sales_funnel(
        shop, start_date: datetime, end_date: datetime, filters: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Calculate sales funnel metrics.

        Args:
            shop: Shop instance
            start_date: Start date for analysis
            end_date: End date for analysis
            filters: Optional filters (channel, device_type, etc.)

        Returns:
            Dictionary with funnel stages and conversion rates
        """
        filters = filters or {}

        # Base querysets
        sessions_qs = CustomerSession.objects.filter(
            shop=shop, started_at__gte=start_date, started_at__lte=end_date
        )

        events_qs = PixelEvent.objects.filter(
            session__shop=shop, timestamp__gte=start_date, timestamp__lte=end_date
        )

        orders_qs = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop, order_date__gte=start_date, order_date__lte=end_date
        )

        # Apply filters
        if filters.get("channel"):
            sessions_qs = sessions_qs.filter(utm_source=filters["channel"])
        if filters.get("device_type"):
            sessions_qs = sessions_qs.filter(device_type=filters["device_type"])

        # Calculate funnel stages
        total_sessions = sessions_qs.count()

        product_views = (
            events_qs.filter(event_type="product_view")
            .values("session")
            .distinct()
            .count()
        )

        add_to_cart = (
            events_qs.filter(event_type="add_to_cart")
            .values("session")
            .distinct()
            .count()
        )

        checkout_started = (
            events_qs.filter(event_type="checkout_started")
            .values("session")
            .distinct()
            .count()
        )

        purchases = orders_qs.filter(is_cancelled=False, is_refunded=False).count()

        # Build funnel stages
        funnel_stages = [
            {
                "stage": "sessions",
                "count": total_sessions,
                "percentage": 100.0,
                "drop_off_rate": 0.0,
            },
            {
                "stage": "product_views",
                "count": product_views,
                "percentage": (
                    (product_views / total_sessions * 100) if total_sessions > 0 else 0
                ),
                "drop_off_rate": (
                    ((total_sessions - product_views) / total_sessions * 100)
                    if total_sessions > 0
                    else 0
                ),
            },
            {
                "stage": "add_to_cart",
                "count": add_to_cart,
                "percentage": (
                    (add_to_cart / total_sessions * 100) if total_sessions > 0 else 0
                ),
                "drop_off_rate": (
                    ((product_views - add_to_cart) / product_views * 100)
                    if product_views > 0
                    else 0
                ),
            },
            {
                "stage": "checkout_started",
                "count": checkout_started,
                "percentage": (
                    (checkout_started / total_sessions * 100)
                    if total_sessions > 0
                    else 0
                ),
                "drop_off_rate": (
                    ((add_to_cart - checkout_started) / add_to_cart * 100)
                    if add_to_cart > 0
                    else 0
                ),
            },
            {
                "stage": "purchase_completed",
                "count": purchases,
                "percentage": (
                    (purchases / total_sessions * 100) if total_sessions > 0 else 0
                ),
                "drop_off_rate": (
                    ((checkout_started - purchases) / checkout_started * 100)
                    if checkout_started > 0
                    else 0
                ),
            },
        ]

        # Calculate average time to purchase
        avg_session_duration = (
            sessions_qs.aggregate(avg_duration=Avg("session_duration"))["avg_duration"]
            or 0
        )

        return {
            "funnel_stages": funnel_stages,
            "average_time_to_purchase": avg_session_duration,
            "overall_conversion_rate": (
                (purchases / total_sessions * 100) if total_sessions > 0 else 0
            ),
        }

    @staticmethod
    def get_sales_trends(
        shop,
        start_date: datetime,
        end_date: datetime,
        granularity: str = "daily",
        filters: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """
        Get sales trends over time.

        Args:
            shop: Shop instance
            start_date: Start date
            end_date: End date
            granularity: 'daily', 'weekly', or 'monthly'
            filters: Optional filters

        Returns:
            Sales trends data with time series
        """
        filters = filters or {}

        # Ensure dates are timezone-aware for correct queryset filtering
        if start_date and timezone.is_naive(start_date):
            start_date = timezone.make_aware(start_date)
        if end_date and timezone.is_naive(end_date):
            end_date = timezone.make_aware(end_date)

        # Choose truncation function based on granularity
        trunc_func = {
            "daily": TruncDay,
            "weekly": TruncWeek,
            "monthly": TruncMonth,
        }.get(granularity, TruncDay)

        # Base queryset
        orders_qs = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop,
            order_date__gte=start_date,
            order_date__lte=end_date,
            is_cancelled=False,
            is_refunded=False,
        )

        # Apply filters
        if filters.get("product_type"):
            orders_qs = orders_qs.filter(
                categories_purchased__contains=filters["product_type"]
            )

        # Calculate summary metrics
        summary = orders_qs.aggregate(
            total_orders=Count("id"),
            total_revenue=Sum("order_total"),
            average_order_value=Avg("order_total"),
        )

        # Calculate total units sold (sum of quantities in products_purchased)
        total_units = 0
        for order in orders_qs:
            for product in order.products_purchased:
                total_units += product.get("quantity", 1)

        # Expose BOTH keys so the frontend gets what it expects:
        #   total_units      – expected by the frontend
        #   total_units_sold – kept for backward compat
        summary["total_units"] = total_units
        summary["total_units_sold"] = total_units
        summary["total_revenue"] = float(summary["total_revenue"] or 0)
        summary["average_order_value"] = float(summary["average_order_value"] or 0)

        # Time series data
        time_series = (
            orders_qs.annotate(period=trunc_func("order_date"))
            .values("period")
            .annotate(
                orders=Count("id"), revenue=Sum("order_total"), aov=Avg("order_total")
            )
            .order_by("period")
        )

        # Pre-compute units sold per period by iterating orders once
        # Build a map: period_date_str -> total_units
        period_units: Dict[str, int] = {}
        for order in orders_qs:
            if granularity == "daily":
                period_key = order.order_date.strftime("%Y-%m-%d")
            elif granularity == "weekly":
                # Align to ISO week start (Monday)
                monday = order.order_date - timedelta(days=order.order_date.weekday())
                period_key = monday.strftime("%Y-%m-%d")
            else:  # monthly
                period_key = order.order_date.strftime("%Y-%m-01")

            units = sum(p.get("quantity", 1) for p in order.products_purchased)
            period_units[period_key] = period_units.get(period_key, 0) + units

        # Format time series
        formatted_time_series = []
        for item in time_series:
            date_str = item["period"].strftime("%Y-%m-%d")
            formatted_time_series.append({
                "date": date_str,
                "orders": item["orders"],
                "revenue": float(item["revenue"] or 0),
                "aov": float(item["aov"] or 0),
                "units_sold": period_units.get(date_str, 0),
            })

        return {"summary": summary, "time_series": formatted_time_series}

    @staticmethod
    def get_abandoned_carts(
        shop, start_date: datetime, end_date: datetime, filters: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Calculate abandoned cart metrics.

        Args:
            shop: Shop instance
            start_date: Start date
            end_date: End date
            filters: Optional filters

        Returns:
            Abandoned cart metrics
        """
        filters = filters or {}

        # Get sessions with abandoned carts
        abandoned_sessions = CustomerSession.objects.filter(
            shop=shop,
            started_at__gte=start_date,
            started_at__lte=end_date,
            abandoned_cart=True,
        )

        # Apply channel filter
        if filters.get("channel"):
            abandoned_sessions = abandoned_sessions.filter(
                utm_source=filters["channel"]
            )

        # Calculate metrics
        total_abandoned = abandoned_sessions.count()
        total_abandoned_value = (
            abandoned_sessions.aggregate(total=Sum("total_cart_value"))["total"] or 0
        )

        # Get total sessions for abandonment rate
        total_sessions = CustomerSession.objects.filter(
            shop=shop, started_at__gte=start_date, started_at__lte=end_date
        ).count()

        abandonment_rate = (
            (total_abandoned / total_sessions * 100) if total_sessions > 0 else 0
        )

        # Get top abandoned products
        abandoned_products = {}
        for session in abandoned_sessions:
            for product_id in session.products_viewed:
                if product_id not in abandoned_products:
                    abandoned_products[product_id] = 0
                abandoned_products[product_id] += 1

        # Sort and get top 10
        top_abandoned = sorted(
            abandoned_products.items(), key=lambda x: x[1], reverse=True
        )[:10]

        return {
            "summary": {
                "total_abandoned_carts": total_abandoned,
                "abandoned_cart_value": float(total_abandoned_value),
                "abandonment_rate": round(abandonment_rate, 2),
                "recovery_rate": 0.0,  # Would need recovery tracking
                "potential_revenue": float(total_abandoned_value)
                * 0.15,  # Estimated 15% recovery
            },
            "top_abandoned_products": [
                {"product_id": product_id, "abandoned_count": count}
                for product_id, count in top_abandoned
            ],
        }

    @staticmethod
    def get_channel_attribution(
        shop, start_date: datetime, end_date: datetime
    ) -> Dict[str, Any]:
        """
        Calculate channel attribution metrics.

        Args:
            shop: Shop instance
            start_date: Start date
            end_date: End date

        Returns:
            Channel attribution data
        """
        from customer_analyze.models import CustomerSession, PixelEvent
        
        # Get sessions grouped by channel
        sessions = (
            CustomerSession.objects.filter(
                shop=shop, started_at__gte=start_date, started_at__lte=end_date
            )
            .values("utm_source")
            .annotate(session_count=Count("id"))
        )

        # Get all orders in the period
        orders = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop,
            order_date__gte=start_date,
            order_date__lte=end_date,
            is_cancelled=False,
            is_refunded=False,
        )

        total_sessions = sum(s["session_count"] for s in sessions)
        total_revenue = float(orders.aggregate(total=Sum("order_total"))["total"] or 0)

        # Build channel data with order linkage
        channels = []
        for session_data in sessions:
            channel = session_data["utm_source"] or "direct"
            session_count = session_data["session_count"]

            # Get sessions for this channel
            channel_sessions = CustomerSession.objects.filter(
                shop=shop,
                started_at__gte=start_date,
                started_at__lte=end_date,
                utm_source=channel
            )
            
            # Find completed purchases (pixel events with order_id)
            completed_events = PixelEvent.objects.filter(
                session__in=channel_sessions,
                event_type='checkout_completed',
                order_id__isnull=False
            ).exclude(order_id='').values_list('order_id', flat=True)
            
            # Get revenue from linked orders
            channel_orders = orders.filter(shopify_order_id__in=completed_events)
            channel_revenue = float(channel_orders.aggregate(total=Sum("order_total"))["total"] or 0)
            channel_order_count = channel_orders.count()
            
            aov = channel_revenue / channel_order_count if channel_order_count > 0 else 0
            conversion_rate = (channel_order_count / session_count * 100) if session_count > 0 else 0
            revenue_percentage = (channel_revenue / total_revenue * 100) if total_revenue > 0 else 0

            channel_data = {
                "channel": channel,
                "sessions": session_count,
                "orders": channel_order_count,
                "revenue": round(channel_revenue, 2),
                "conversion_rate": round(conversion_rate, 2),
                "aov": round(aov, 2),
                "percentage_of_revenue": round(revenue_percentage, 2),
                "cac": 0.0,  # Would need ad spend data
                "roas": 0.0,
            }
            channels.append(channel_data)

        # Calculate overall conversion rate
        total_orders = sum(ch["orders"] for ch in channels)
        overall_conversion = (total_orders / total_sessions * 100) if total_sessions > 0 else 0

        return {
            "summary": {
                "total_sessions": total_sessions,
                "total_revenue": round(total_revenue, 2),
                "conversion_rate": round(overall_conversion, 2),
            },
            "channels": channels,
        }
