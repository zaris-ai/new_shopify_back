"""
Dashboard Overview API View
"""

import logging

from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from datetime import datetime, timedelta
from django.utils import timezone
from django.db.models import Sum, Count, Avg

from store.authentication import ShopifyAuthentication
from store.permissions import IsShopActive
from store.models import CustomerPurchaseHistory, ProductSnapshot
from store_analyze.services.intent_service import StoreIntentService

logger = logging.getLogger(__name__)


class DashboardOverviewView(APIView):
    """
    Get dashboard overview with key metrics.

    Provides a summary of:
    - Sales metrics
    - Conversion rates
    - Top products
    - Customer segments
    """

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Dashboard Overview",
        description="Get high-level dashboard metrics and KPIs",
        tags=["Dashboard"],
    )
    def get(self, request):
        shop = request.user  # ShopifyAuthentication sets request.user to Shop instance

        # ── Period resolution ─────────────────────────────────────────
        # Explicit date range takes precedence; otherwise use ?days= (7/30/90).
        # Invalid or out-of-range values fall back to 30.
        start_date_param = request.query_params.get("start_date")
        end_date_param = request.query_params.get("end_date")

        if start_date_param and end_date_param:
            try:
                end_date = timezone.make_aware(
                    datetime.strptime(end_date_param, "%Y-%m-%d")
                )
                start_date = timezone.make_aware(
                    datetime.strptime(start_date_param, "%Y-%m-%d")
                )
            except ValueError:
                end_date = timezone.now()
                start_date = end_date - timedelta(days=29)
        else:
            try:
                days = int(request.query_params.get("days", 30))
                if days not in (7, 30, 90):
                    days = 30
            except (ValueError, TypeError):
                days = 30
            # Inclusive trailing window: today minus (days-1) through today
            end_date = timezone.now()
            start_date = end_date - timedelta(days=days - 1)

        # ── Sales metrics (selected period) ──────────────────────────
        orders_last_30 = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop,
            order_date__gte=start_date,
            order_date__lte=end_date,
            is_cancelled=False,
            is_refunded=False,
        )

        sales_metrics = orders_last_30.aggregate(
            total_orders=Count("id"),
            total_revenue=Sum("order_total"),
            average_order_value=Avg("order_total"),
        )

        # Compute units sold from real line-item quantities
        units_sold_30d = 0
        for order in orders_last_30:
            for product in order.products_purchased:
                units_sold_30d += product.get("quantity", 1)

        # ── Lifetime metrics (all time, non-cancelled/refunded) ──────
        orders_lifetime = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop,
            is_cancelled=False,
            is_refunded=False,
        )

        lifetime_metrics = orders_lifetime.aggregate(
            total_orders=Count("id"),
            total_revenue=Sum("order_total"),
            average_order_value=Avg("order_total"),
        )

        units_sold_lifetime = 0
        for order in orders_lifetime:
            for product in order.products_purchased:
                units_sold_lifetime += product.get("quantity", 1)

        # ── Top products (derive from real order-backed aggregates) ──
        top_products = ProductSnapshot.objects.filter(
            shop=shop, status__iexact="active"
        ).order_by("-revenue")[:5]

        top_products_data = [
            {
                "product_id": p.shopify_product_id,
                "title": p.title,
                "revenue": float(p.revenue),
                "units_sold": p.purchase_count,
            }
            for p in top_products
        ]

        # ── Sync freshness ───────────────────────────────────────────
        # last_synced  – ISO-8601 timestamp of the last successful order
        #                sync, or null if orders have never been synced.
        #                Source: shop.last_sync_at, set only at the end of
        #                the sync_shop_orders Celery task after all orders
        #                are fetched and processed — never on task
        #                acceptance or enqueue.

        # ── Intent cards ─────────────────────────────────────────────
        try:
            intent_cards = StoreIntentService.get_intent_cards(
                shop,
                start_date=start_date,
                end_date=end_date,
                limit=5,
            )
        except Exception:
            logger.exception(
                "Failed to generate intent cards for shop=%s", shop.shopify_domain
            )
            intent_cards = []

        return Response(
            {
                "last_synced": (
                    shop.last_sync_at.isoformat() if shop.last_sync_at else None
                ),
                "period": {
                    "start_date": start_date.strftime("%Y-%m-%d"),
                    "end_date": end_date.strftime("%Y-%m-%d"),
                },
                "sales": {
                    "total_orders": sales_metrics["total_orders"],
                    "total_revenue": float(sales_metrics["total_revenue"] or 0),
                    "average_order_value": float(
                        sales_metrics["average_order_value"] or 0
                    ),
                    "total_units": units_sold_30d,
                },
                "lifetime": {
                    "total_orders": lifetime_metrics["total_orders"],
                    "total_revenue": float(lifetime_metrics["total_revenue"] or 0),
                    "average_order_value": float(
                        lifetime_metrics["average_order_value"] or 0
                    ),
                    "total_units": units_sold_lifetime,
                },
                "top_products": top_products_data,
                "intent_cards": intent_cards,
                # Session and customer panels disabled for MVP (requires PCD approval).
                # Re-enable after obtaining read_customers and read_customer_events scopes.
            },
            status=status.HTTP_200_OK,
        )
