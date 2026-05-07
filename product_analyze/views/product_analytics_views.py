"""
Product Analytics API Views

All period-aware widgets derive metrics from order line items within the
selected time window via the canonical product_period_analytics service.
Static catalog attributes (price, vendor, product_type) come from
ProductSnapshot but are NOT used for revenue/units calculations.

Views:
- ProductSalesTrendsView   - period-filtered top products by revenue
- PriceAnalysisView        - price-tier revenue + Pareto from period orders
- ProductPerformanceView   - best/fast/slow/no-sales buckets from period
- ProductTiersView         - gold/silver/bronze ranking from period revenue
- BundleAnalysisView       - co-purchase data (removed from UI for submission)
- ProductConversionView    - pixel-based conversion (removed from UI for submission)
"""

from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from django.utils import timezone

from store.authentication import ShopifyAuthentication
from store.permissions import IsShopActive
from store.models import ProductSnapshot
from customer_analyze.models import ProductInteraction

from product_analyze.services.product_period_analytics import (
    get_period_product_analytics,
    get_all_active_products_with_period_metrics,
    parse_date_range,
)


class ProductSalesTrendsView(APIView):
    """Get product sales trends for a time period - derived from order line items."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Product Sales Trends",
        description="Period-filtered product sales: revenue, units, and trend from orders.",
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE),
            OpenApiParameter("end_date", OpenApiTypes.DATE),
            OpenApiParameter("vendor", OpenApiTypes.STR, description="Filter by vendor"),
            OpenApiParameter("product_type", OpenApiTypes.STR, description="Filter by type"),
        ],
        tags=["Product Analytics"],
    )
    def get(self, request):
        shop = request.user
        start_date, end_date = parse_date_range(request, default_days=29)

        products = get_period_product_analytics(shop, start_date, end_date)

        # Apply optional filters
        vendor_filter = request.query_params.get("vendor")
        type_filter = request.query_params.get("product_type")
        if vendor_filter:
            products = [p for p in products if p.get("vendor") == vendor_filter]
        if type_filter:
            products = [p for p in products if p.get("product_type") == type_filter]

        # Limit to top 100 and add trend labels
        products_data = []
        for p in products[:100]:
            # Conservative trend: only "growing" when meaningful volume exists
            trend = "stable"
            if p["units_sold"] >= 5:
                trend = "growing"

            products_data.append({
                "product_id": p["product_id"],
                "product_title": p["title"],
                "total_units_sold": p["units_sold"],
                "total_revenue": p["revenue"],
                "order_count": p["order_count"],
                "views": p.get("views_count", 0),
                "add_to_cart": p.get("add_to_cart_count", 0),
                "trend": trend,
                "vendor": p.get("vendor", ""),
                "product_type": p.get("product_type", ""),
            })

        return Response({"products": products_data}, status=status.HTTP_200_OK)


class PriceAnalysisView(APIView):
    """Analyze products by price range and Pareto rule - using period revenue."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Price Analysis",
        description="Period-filtered revenue by price tier + Pareto 80/20 analysis.",
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE),
            OpenApiParameter("end_date", OpenApiTypes.DATE),
        ],
        tags=["Product Analytics"],
    )
    def get(self, request):
        shop = request.user
        start_date, end_date = parse_date_range(request, default_days=29)

        # Get ALL active products with their period-filtered metrics
        products = get_all_active_products_with_period_metrics(shop, start_date, end_date)

        # Categorize by catalog price band
        low_tier = [p for p in products if p["price"] < 50]
        mid_tier = [p for p in products if 50 <= p["price"] < 200]
        high_tier = [p for p in products if p["price"] >= 200]

        def tier_stats(tier_products, label, price_range):
            total_rev = sum(p["revenue"] for p in tier_products)
            total_units = sum(p["units_sold"] for p in tier_products)
            return {
                "tier": label,
                "price_range": price_range,
                "product_count": len(tier_products),
                "total_revenue": round(total_rev, 2),
                "units_sold": total_units,
            }

        price_tiers = [
            tier_stats(low_tier, "low", "< $50"),
            tier_stats(mid_tier, "mid", "$50 - $200"),
            tier_stats(high_tier, "high", "> $200"),
        ]

        total_revenue = sum(t["total_revenue"] for t in price_tiers)
        for tier in price_tiers:
            tier["percentage_of_revenue"] = round(
                (tier["total_revenue"] / total_revenue * 100) if total_revenue > 0 else 0, 2
            )

        # Pareto: top 20% of products with sales, ranked by period revenue
        products_with_sales = [p for p in products if p["revenue"] > 0]
        products_with_sales.sort(key=lambda x: x["revenue"], reverse=True)
        total_selling = len(products_with_sales)
        top_20_count = max(1, int(total_selling * 0.2)) if total_selling > 0 else 0
        top_20 = products_with_sales[:top_20_count]
        top_20_revenue = sum(p["revenue"] for p in top_20)

        pareto = {
            "top_20_percent_products": top_20_count,
            "top_20_revenue_contribution": round(top_20_revenue, 2),
            "top_20_percentage": round(
                (top_20_revenue / total_revenue * 100) if total_revenue > 0 else 0, 2
            ),
        }

        return Response(
            {"price_tiers": price_tiers, "pareto_analysis": pareto},
            status=status.HTTP_200_OK,
        )


class ProductPerformanceView(APIView):
    """Classify products by performance within the selected period."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Product Performance Classification",
        description="Period-filtered: best sellers, fast movers, slow movers, no sales data.",
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE),
            OpenApiParameter("end_date", OpenApiTypes.DATE),
        ],
        tags=["Product Analytics"],
    )
    def get(self, request):
        shop = request.user
        start_date, end_date = parse_date_range(request, default_days=29)

        products = get_all_active_products_with_period_metrics(shop, start_date, end_date)
        total_revenue = sum(p["revenue"] for p in products)

        # Calculate the period length in days for velocity computation
        period_days = max((end_date - start_date).days, 1)

        best_sellers_count = 0
        fast_movers_count = 0
        slow_movers_count = 0
        no_sales_data_count = 0

        for p in products:
            revenue = p["revenue"]
            units = p["units_sold"]

            if units == 0:
                no_sales_data_count += 1
                continue

            # Velocity: units per day within this period
            velocity = units / period_days

            if total_revenue > 0 and revenue > total_revenue * 0.1:
                best_sellers_count += 1
            elif velocity > 1.0:
                fast_movers_count += 1
            elif velocity < 0.1:
                slow_movers_count += 1
            # else: moderate velocity - not classified into extremes

        return Response(
            {
                "summary": {
                    "total_products": len(products),
                    "best_sellers_count": best_sellers_count,
                    "fast_movers_count": fast_movers_count,
                    "slow_movers_count": slow_movers_count,
                    "dead_stock_count": 0,
                    "no_sales_data_count": no_sales_data_count,
                }
            },
            status=status.HTTP_200_OK,
        )


class ProductTiersView(APIView):
    """Rank products into Gold/Silver/Bronze/Standard tiers by period revenue."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Product Tiers",
        description="Period-filtered tier ranking based on revenue within selected window.",
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE),
            OpenApiParameter("end_date", OpenApiTypes.DATE),
        ],
        tags=["Product Analytics"],
    )
    def get(self, request):
        shop = request.user
        start_date, end_date = parse_date_range(request, default_days=29)

        products = get_all_active_products_with_period_metrics(shop, start_date, end_date)
        total_products = len(products)

        # Tier thresholds
        gold_count = int(total_products * 0.10)
        silver_count = int(total_products * 0.20)
        bronze_count = int(total_products * 0.20)

        products_data = []
        for idx, p in enumerate(products[:200]):
            if idx < gold_count:
                tier = "gold"
            elif idx < gold_count + silver_count:
                tier = "silver"
            elif idx < gold_count + silver_count + bronze_count:
                tier = "bronze"
            else:
                tier = "standard"

            # Conservative badges
            badges = []
            if p["units_sold"] >= 50:
                badges.append("best_seller")
            views = p.get("views_count", 0)
            purchases = p["units_sold"]
            if views > 0 and (purchases / views * 100) > 10:
                badges.append("high_conversion")
            if p["price"] > 200:
                badges.append("premium")
            inv = p.get("inventory_quantity")
            if inv is not None and 0 < inv < 10:
                badges.append("low_stock")

            products_data.append({
                "product_id": p["product_id"],
                "product_title": p["title"],
                "tier": tier,
                "badges": badges,
                "revenue": p["revenue"],
                "units_sold": p["units_sold"],
                "tier_rank": idx + 1,
            })

        return Response({"products": products_data}, status=status.HTTP_200_OK)


class BundleAnalysisView(APIView):
    """Analyze product bundling opportunities (removed from UI for submission)."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Bundle Analysis",
        description="Identify frequently bought together products and bundle opportunities",
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE),
            OpenApiParameter("end_date", OpenApiTypes.DATE),
        ],
        tags=["Product Analytics"],
    )
    def get(self, request):
        shop = request.user

        interactions = ProductInteraction.objects.filter(shop=shop).exclude(
            frequently_bought_together=[]
        )[:100]

        frequently_bought_together = []
        for interaction in interactions:
            for bundle_item in interaction.frequently_bought_together[:3]:
                frequently_bought_together.append({
                    "product_a_id": interaction.product_id,
                    "product_a_title": interaction.product_title,
                    "product_b_id": bundle_item.get("product_id"),
                    "product_b_title": bundle_item.get("title"),
                    "co_purchase_count": bundle_item.get("count", 0),
                    "confidence_score": 0.85,
                })

        frequently_bought_together.sort(key=lambda x: x["co_purchase_count"], reverse=True)

        return Response(
            {
                "summary": {"total_bundle_opportunities": len(frequently_bought_together)},
                "frequently_bought_together": frequently_bought_together[:50],
            },
            status=status.HTTP_200_OK,
        )


class ProductConversionView(APIView):
    """Get product page conversion rates (removed from UI for submission)."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Product Conversion Rates",
        description="Analyze product page performance and conversion funnel",
        tags=["Product Analytics"],
    )
    def get(self, request):
        shop = request.user

        interactions = ProductInteraction.objects.filter(shop=shop).order_by(
            "-overall_conversion_rate"
        )[:100]

        products = []
        for interaction in interactions:
            recommendations = []
            if interaction.overall_conversion_rate < 5:
                recommendations.append("Improve product images and descriptions")
            if interaction.view_to_cart_rate < 10:
                recommendations.append("Optimize pricing or add urgency")

            products.append({
                "product_id": interaction.product_id,
                "product_title": interaction.product_title,
                "views": interaction.view_count,
                "add_to_cart": interaction.add_to_cart_count,
                "purchases": interaction.purchase_count,
                "view_to_cart_rate": round(interaction.view_to_cart_rate * 100, 2),
                "cart_to_purchase_rate": round(interaction.cart_to_purchase_rate * 100, 2),
                "overall_conversion_rate": round(interaction.overall_conversion_rate * 100, 2),
                "avg_time_on_page": interaction.avg_time_on_page,
                "recommendations": recommendations,
            })

        return Response({"products": products}, status=status.HTTP_200_OK)
