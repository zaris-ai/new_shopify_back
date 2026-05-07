"""
Product analytics views.
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from django.db.models import Sum, Avg, Count, Q
from store.models import ProductSnapshot
from store.authentication import ShopifyAuthentication
from store.permissions import IsShopActive


class ProductAnalyticsView(APIView):
    """
    Get comprehensive product analytics.

    Query parameters:
    - days: Time range (default: 30)
    - sort_by: Field to sort by (default: purchase_count)
    - order: asc/desc (default: desc)
    - product_type: Filter by product type
    - vendor: Filter by vendor

    Returns:
    - Summary metrics
    - Top performing products
    - Low stock alerts
    - Poor performers
    - Category/vendor breakdown
    """

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    def get(self, request):
        shop = request.shop

        # Get query parameters
        sort_by = request.GET.get("sort_by", "purchase_count")
        order = request.GET.get("order", "desc")
        product_type = request.GET.get("product_type", None)
        vendor = request.GET.get("vendor", None)

        # Base queryset
        products = ProductSnapshot.objects.filter(shop=shop)

        # Apply filters
        if product_type:
            products = products.filter(product_type=product_type)
        if vendor:
            products = products.filter(vendor=vendor)

        # Calculate overall metrics
        total_products = products.count()
        total_views = products.aggregate(Sum("views_count"))["views_count__sum"] or 0
        total_add_to_cart = (
            products.aggregate(Sum("add_to_cart_count"))["add_to_cart_count__sum"] or 0
        )
        total_purchases = (
            products.aggregate(Sum("purchase_count"))["purchase_count__sum"] or 0
        )

        # Calculate average conversion rates
        avg_conversion = 0
        avg_cart_conversion = 0
        if total_views > 0:
            avg_conversion = (total_purchases / total_views) * 100
        if total_add_to_cart > 0:
            avg_cart_conversion = (total_purchases / total_add_to_cart) * 100

        # Get top performers
        sort_field = sort_by if order == "asc" else f"-{sort_by}"
        top_products = products.order_by(sort_field)[:10].values(
            "id",
            "shopify_product_id",
            "title",
            "sku",
            "price",
            "compare_at_price",
            "inventory_quantity",
            "vendor",
            "product_type",
            "views_count",
            "add_to_cart_count",
            "purchase_count",
            "revenue",
        )

        # Calculate conversion rates for top products
        top_products_list = list(top_products)
        for product in top_products_list:
            views = product["views_count"] or 0
            cart = product["add_to_cart_count"] or 0
            purchases = product["purchase_count"] or 0

            product["conversion_rate"] = (purchases / views * 100) if views > 0 else 0
            product["cart_conversion_rate"] = (
                (purchases / cart * 100) if cart > 0 else 0
            )
            product["price"] = float(product["price"])
            product["revenue"] = float(product["revenue"])
            if product["compare_at_price"]:
                product["compare_at_price"] = float(product["compare_at_price"])

        # Get low stock products
        low_stock = (
            products.filter(inventory_quantity__lt=10, inventory_quantity__gt=0)
            .order_by("inventory_quantity")[:10]
            .values(
                "id",
                "shopify_product_id",
                "title",
                "inventory_quantity",
                "purchase_count",
            )
        )

        # Get out of stock products
        out_of_stock = products.filter(
            Q(inventory_quantity=0) | Q(inventory_quantity__isnull=True)
        ).count()

        # Get poor performers (low conversion)
        poor_performers = []
        for product in products.filter(views_count__gt=10):
            conversion = (
                (product.purchase_count / product.views_count * 100)
                if product.views_count > 0
                else 0
            )
            if conversion < 1:  # Less than 1% conversion
                poor_performers.append(
                    {
                        "id": product.id,
                        "shopify_product_id": product.shopify_product_id,
                        "title": product.title,
                        "views_count": product.views_count,
                        "purchase_count": product.purchase_count,
                        "conversion_rate": conversion,
                    }
                )

        poor_performers = sorted(poor_performers, key=lambda x: x["conversion_rate"])[
            :10
        ]

        # Get product type breakdown
        type_breakdown = (
            products.values("product_type")
            .annotate(
                count=Count("id"),
                total_purchases=Sum("purchase_count"),
                total_views=Sum("views_count"),
                total_revenue=Sum("revenue"),
            )
            .order_by("-total_purchases")[:10]
        )

        type_breakdown_list = []
        for item in type_breakdown:
            views = item["total_views"] or 0
            purchases = item["total_purchases"] or 0
            type_breakdown_list.append(
                {
                    "product_type": item["product_type"] or "Uncategorized",
                    "count": item["count"],
                    "total_purchases": purchases,
                    "total_views": views,
                    "total_revenue": float(item["total_revenue"] or 0),
                    "conversion_rate": (purchases / views * 100) if views > 0 else 0,
                }
            )

        # Get vendor breakdown
        vendor_breakdown = (
            products.values("vendor")
            .annotate(
                count=Count("id"),
                total_purchases=Sum("purchase_count"),
                total_views=Sum("views_count"),
                total_revenue=Sum("revenue"),
            )
            .order_by("-total_purchases")[:10]
        )

        vendor_breakdown_list = []
        for item in vendor_breakdown:
            views = item["total_views"] or 0
            purchases = item["total_purchases"] or 0
            vendor_breakdown_list.append(
                {
                    "vendor": item["vendor"] or "Unknown",
                    "count": item["count"],
                    "total_purchases": purchases,
                    "total_views": views,
                    "total_revenue": float(item["total_revenue"] or 0),
                    "conversion_rate": (purchases / views * 100) if views > 0 else 0,
                }
            )

        return Response(
            {
                "summary": {
                    "total_products": total_products,
                    "total_views": total_views,
                    "total_add_to_cart": total_add_to_cart,
                    "total_purchases": total_purchases,
                    "avg_conversion_rate": round(avg_conversion, 2),
                    "avg_cart_conversion_rate": round(avg_cart_conversion, 2),
                    "low_stock_count": len(low_stock),
                    "out_of_stock_count": out_of_stock,
                },
                "top_products": top_products_list,
                "low_stock": list(low_stock),
                "poor_performers": poor_performers,
                "type_breakdown": type_breakdown_list,
                "vendor_breakdown": vendor_breakdown_list,
            }
        )
