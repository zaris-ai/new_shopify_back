"""
Order and customer analytics views.
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from django.db.models import Sum, Avg, Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone
from datetime import timedelta

from store.models import CustomerPurchaseHistory
from store.authentication import ShopifyAuthentication
from store.permissions import IsShopActive


class OrderAnalyticsView(APIView):
    """
    Get comprehensive order analytics.

    Query parameters:
    - days: Time range to analyze (default: 30)

    Returns:
    - Order summary metrics
    - Status breakdown
    - Discount usage
    - Orders trend (daily)
    - Top selling products
    - Top discount codes
    - Top categories
    """

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    def get(self, request):
        shop = request.user  # ShopifyAuthentication sets request.user to Shop instance

        # Get query parameters
        days = int(request.GET.get("days", 30))

        # Calculate date range
        end_date = timezone.now()
        start_date = end_date - timedelta(days=days)

        # Get all orders
        orders = CustomerPurchaseHistory.objects.filter(customer__shop=shop)

        # Get orders in date range
        recent_orders = orders.filter(order_date__gte=start_date)

        # Overall metrics
        total_orders = orders.count()
        recent_orders_count = recent_orders.count()

        total_revenue = orders.aggregate(Sum("order_total"))["order_total__sum"] or 0
        recent_revenue = (
            recent_orders.aggregate(Sum("order_total"))["order_total__sum"] or 0
        )

        avg_order_value = orders.aggregate(Avg("order_total"))["order_total__avg"] or 0
        recent_avg_order_value = (
            recent_orders.aggregate(Avg("order_total"))["order_total__avg"] or 0
        )

        # Order status breakdown
        fulfilled_count = recent_orders.filter(fulfillment_status="fulfilled").count()
        pending_count = recent_orders.filter(
            Q(fulfillment_status="") | Q(fulfillment_status__isnull=True)
        ).count()
        cancelled_count = recent_orders.filter(is_cancelled=True).count()
        refunded_count = recent_orders.filter(is_refunded=True).count()

        # Discount usage
        orders_with_discount = (
            recent_orders.filter(discount_code_used__isnull=False)
            .exclude(discount_code_used="")
            .count()
        )
        total_discounts = (
            recent_orders.aggregate(Sum("discount_amount"))["discount_amount__sum"] or 0
        )

        # Orders by day (for trends)
        orders_by_day = (
            recent_orders.annotate(date=TruncDate("order_date"))
            .values("date")
            .annotate(count=Count("id"), revenue=Sum("order_total"))
            .order_by("date")
        )

        orders_trend = []
        for item in orders_by_day:
            orders_trend.append(
                {
                    "date": item["date"].strftime("%Y-%m-%d"),
                    "count": item["count"],
                    "revenue": float(item["revenue"] or 0),
                }
            )

        # Top selling products (from order data)
        product_sales = {}
        for order in recent_orders:
            for product in order.products_purchased:
                product_id = product.get("id")
                if product_id:
                    if product_id not in product_sales:
                        product_sales[product_id] = {
                            "product_id": product_id,
                            "title": product.get("title", "Unknown"),
                            "quantity": 0,
                            "revenue": 0,
                        }
                    quantity = product.get("quantity", 1)
                    price = float(product.get("price", 0))
                    product_sales[product_id]["quantity"] += quantity
                    product_sales[product_id]["revenue"] += quantity * price

        top_products_by_sales = sorted(
            product_sales.values(), key=lambda x: x["quantity"], reverse=True
        )[:10]

        # Discount code usage
        discount_codes = (
            recent_orders.filter(discount_code_used__isnull=False)
            .exclude(discount_code_used="")
            .values("discount_code_used")
            .annotate(usage_count=Count("id"), total_discount=Sum("discount_amount"))
            .order_by("-usage_count")[:10]
        )

        discount_codes_list = []
        for item in discount_codes:
            discount_codes_list.append(
                {
                    "code": item["discount_code_used"],
                    "usage_count": item["usage_count"],
                    "total_discount": float(item["total_discount"] or 0),
                }
            )

        # Category analysis
        category_sales = {}
        for order in recent_orders:
            for category in order.categories_purchased:
                if category not in category_sales:
                    category_sales[category] = {
                        "category": category,
                        "order_count": 0,
                        "revenue": 0,
                    }
                category_sales[category]["order_count"] += 1

        # Calculate revenue per category from products
        for order in recent_orders:
            for product in order.products_purchased:
                # Try to match category from order categories
                quantity = product.get("quantity", 1)
                price = float(product.get("price", 0))
                revenue_share = quantity * price

                # Distribute revenue across order categories
                if order.categories_purchased:
                    revenue_per_category = revenue_share / len(
                        order.categories_purchased
                    )
                    for category in order.categories_purchased:
                        if category in category_sales:
                            category_sales[category]["revenue"] += revenue_per_category

        top_categories = sorted(
            category_sales.values(), key=lambda x: x["order_count"], reverse=True
        )[:10]

        return Response(
            {
                "summary": {
                    "total_orders": total_orders,
                    "recent_orders": recent_orders_count,
                    "total_revenue": float(total_revenue),
                    "recent_revenue": float(recent_revenue),
                    "avg_order_value": float(avg_order_value),
                    "recent_avg_order_value": float(recent_avg_order_value),
                    "days_analyzed": days,
                },
                "status_breakdown": {
                    "fulfilled": fulfilled_count,
                    "pending": pending_count,
                    "cancelled": cancelled_count,
                    "refunded": refunded_count,
                },
                "discount_usage": {
                    "orders_with_discount": orders_with_discount,
                    "total_discounts": float(total_discounts),
                    "discount_rate": (
                        (orders_with_discount / recent_orders_count * 100)
                        if recent_orders_count > 0
                        else 0
                    ),
                },
                "orders_trend": orders_trend,
                "top_products": top_products_by_sales,
                "top_discount_codes": discount_codes_list,
                "top_categories": top_categories,
            }
        )
