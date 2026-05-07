"""
Store-wide analytics views.

NOTE: This module is SHADOWED by the store_analyze/views/ package and is not
imported at runtime.  Kept for reference only.  The active dashboard view lives
in store_analyze/views/dashboard_views.py.
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from django.db.models import Sum, Avg, Count
from store.models import ProductSnapshot, CustomerPurchaseHistory
from store.authentication import ShopifyAuthentication
from store.permissions import IsShopActive


class DashboardMetricsView(APIView):
    """
    Get comprehensive dashboard metrics for a shop.

    Returns shop-wide overview including:
    - Product metrics
    - Order metrics

    NOTE: Customer metrics (segments, VIP, at-risk) removed for PCD compliance.
    Re-enable after obtaining read_customers scope.
    """

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    def get(self, request):
        shop = request.shop

        # Product metrics
        products = ProductSnapshot.objects.filter(shop=shop)
        total_products = products.count()
        avg_conversion = (
            products.aggregate(Avg("purchase_count"))["purchase_count__avg"] or 0
        )

        total_views = products.aggregate(Sum("views_count"))["views_count__sum"] or 0
        total_purchases = (
            products.aggregate(Sum("purchase_count"))["purchase_count__sum"] or 0
        )
        total_revenue = products.aggregate(Sum("revenue"))["revenue__sum"] or 0

        # Order metrics
        orders = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop,
            is_cancelled=False,
            is_refunded=False,
        )
        total_orders = orders.count()
        avg_order_value = orders.aggregate(Avg("order_total"))["order_total__avg"] or 0

        fulfilled_orders = orders.filter(fulfillment_status="fulfilled").count()

        return Response(
            {
                "products": {
                    "total": total_products,
                    "total_views": total_views,
                    "total_purchases": total_purchases,
                    "avg_conversion": float(avg_conversion),
                    "total_revenue": float(total_revenue),
                },
                "orders": {
                    "total": total_orders,
                    "fulfilled": fulfilled_orders,
                    "avg_order_value": float(avg_order_value),
                },
            }
        )
