"""
Sales Analytics API Views
"""

from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from datetime import datetime, timedelta
from django.utils import timezone

from store.authentication import ShopifyAuthentication
from store.permissions import IsShopActive
from store_analyze.services import SalesAnalyticsService


class SalesFunnelView(APIView):
    """
    Get sales funnel metrics and conversion rates.

    Tracks customer journey from session to purchase:
    - Sessions → Product Views → Add to Cart → Checkout → Purchase
    """

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Sales Funnel",
        description="Calculate sales funnel metrics with conversion rates at each stage",
        parameters=[
            OpenApiParameter(
                "start_date", OpenApiTypes.DATE, description="Start date (YYYY-MM-DD)"
            ),
            OpenApiParameter(
                "end_date", OpenApiTypes.DATE, description="End date (YYYY-MM-DD)"
            ),
            OpenApiParameter(
                "channel", OpenApiTypes.STR, description="Filter by traffic channel"
            ),
            OpenApiParameter(
                "device_type", OpenApiTypes.STR, description="Filter by device type"
            ),
        ],
        tags=["Sales Analytics"],
    )
    def get(self, request):
        shop = request.user  # ShopifyAuthentication sets request.user to Shop instance

        # Parse date parameters
        end_date = request.query_params.get("end_date")
        start_date = request.query_params.get("start_date")

        if end_date:
            # Parse date and set to end-of-day so all orders placed today are included
            end_date = timezone.make_aware(
                datetime.strptime(end_date, "%Y-%m-%d").replace(
                    hour=23, minute=59, second=59
                )
            )
        else:
            end_date = timezone.now()

        if start_date:
            start_date = timezone.make_aware(datetime.strptime(start_date, "%Y-%m-%d"))
        else:
            start_date = end_date - timedelta(days=29)

        # Get filters
        filters = {}
        if request.query_params.get("channel"):
            filters["channel"] = request.query_params.get("channel")
        if request.query_params.get("device_type"):
            filters["device_type"] = request.query_params.get("device_type")

        # Calculate funnel
        data = SalesAnalyticsService.get_sales_funnel(
            shop=shop, start_date=start_date, end_date=end_date, filters=filters
        )

        return Response(data, status=status.HTTP_200_OK)


class SalesTrendsView(APIView):
    """
    Get sales trends over time.

    Provides time-series data for:
    - Total orders
    - Total revenue
    - Average Order Value (AOV)
    - Units sold
    """

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Sales Trends",
        description="Get time-series sales data with configurable granularity",
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE),
            OpenApiParameter("end_date", OpenApiTypes.DATE),
            OpenApiParameter(
                "granularity",
                OpenApiTypes.STR,
                description="daily, weekly, or monthly",
                default="daily",
            ),
            OpenApiParameter(
                "product_type", OpenApiTypes.STR, description="Filter by product type"
            ),
        ],
        tags=["Sales Analytics"],
    )
    def get(self, request):
        shop = request.user  # ShopifyAuthentication sets request.user to Shop instance

        # Parse parameters
        end_date = request.query_params.get("end_date")
        start_date = request.query_params.get("start_date")
        granularity = request.query_params.get("granularity", "daily")

        if end_date:
            # Parse date and set to end-of-day so all orders placed today are included
            end_date = timezone.make_aware(
                datetime.strptime(end_date, "%Y-%m-%d").replace(
                    hour=23, minute=59, second=59
                )
            )
        else:
            end_date = timezone.now()

        if start_date:
            start_date = timezone.make_aware(datetime.strptime(start_date, "%Y-%m-%d"))
        else:
            start_date = end_date - timedelta(days=29)

        filters = {}
        if request.query_params.get("product_type"):
            filters["product_type"] = request.query_params.get("product_type")

        # Get trends
        data = SalesAnalyticsService.get_sales_trends(
            shop=shop,
            start_date=start_date,
            end_date=end_date,
            granularity=granularity,
            filters=filters,
        )

        return Response(data, status=status.HTTP_200_OK)


class AbandonedCartsView(APIView):
    """
    Get abandoned cart analytics.

    Tracks:
    - Abandoned cart count and value
    - Abandonment rate
    - Top abandoned products
    """

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Abandoned Cart Analytics",
        description="Analyze abandoned cart metrics and identify recovery opportunities",
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE),
            OpenApiParameter("end_date", OpenApiTypes.DATE),
            OpenApiParameter(
                "channel", OpenApiTypes.STR, description="Filter by traffic channel"
            ),
        ],
        tags=["Sales Analytics"],
    )
    def get(self, request):
        shop = request.user  # ShopifyAuthentication sets request.user to Shop instance

        # Parse parameters
        end_date = request.query_params.get("end_date")
        start_date = request.query_params.get("start_date")

        if end_date:
            # Parse date and set to end-of-day so all orders placed today are included
            end_date = timezone.make_aware(
                datetime.strptime(end_date, "%Y-%m-%d").replace(
                    hour=23, minute=59, second=59
                )
            )
        else:
            end_date = timezone.now()

        if start_date:
            start_date = timezone.make_aware(datetime.strptime(start_date, "%Y-%m-%d"))
        else:
            start_date = end_date - timedelta(days=29)

        filters = {}
        if request.query_params.get("channel"):
            filters["channel"] = request.query_params.get("channel")

        # Get abandoned cart data
        data = SalesAnalyticsService.get_abandoned_carts(
            shop=shop, start_date=start_date, end_date=end_date, filters=filters
        )

        return Response(data, status=status.HTTP_200_OK)


class ChannelAttributionView(APIView):
    """
    Get marketing channel attribution data.

    Analyzes:
    - Traffic by channel
    - Conversion rates by channel
    - Revenue attribution
    """

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Channel Attribution",
        description="Analyze marketing channel performance and attribution",
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE),
            OpenApiParameter("end_date", OpenApiTypes.DATE),
        ],
        tags=["Sales Analytics"],
    )
    def get(self, request):
        shop = request.user  # ShopifyAuthentication sets request.user to Shop instance

        # Parse parameters
        end_date = request.query_params.get("end_date")
        start_date = request.query_params.get("start_date")

        if end_date:
            # Parse date and set to end-of-day so all orders placed today are included
            end_date = timezone.make_aware(
                datetime.strptime(end_date, "%Y-%m-%d").replace(
                    hour=23, minute=59, second=59
                )
            )
        else:
            end_date = timezone.now()

        if start_date:
            start_date = timezone.make_aware(datetime.strptime(start_date, "%Y-%m-%d"))
        else:
            start_date = end_date - timedelta(days=29)

        # Get channel attribution
        data = SalesAnalyticsService.get_channel_attribution(
            shop=shop, start_date=start_date, end_date=end_date
        )

        return Response(data, status=status.HTTP_200_OK)
