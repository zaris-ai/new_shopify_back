"""
Customer ViewSet for CRUD and basic operations.
"""

from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Count, Sum, Avg
from django.conf import settings
from django.utils import timezone
from django.db.models import Q

from store.models import CustomerProfile, CustomerPurchaseHistory, Shop
from customer_analyze.serializers import (
    CustomerProfileSerializer,
    CustomerPurchaseHistorySerializer,
    CustomerSegmentSummarySerializer,
)
from store.permissions import IsShopActive
from store.services.customer_behavior_service import CustomerBehaviorService

import logging

logger = logging.getLogger(__name__)


class CustomerViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API for customer data and analytics.

    Endpoints:
    - GET /customers/ - List all customers with filtering
    - GET /customers/{id}/ - Get customer details
    - GET /customers/segments/ - Get segment summary
    - GET /customers/{id}/purchase_history/ - Get purchase history
    - GET /customers/analytics/ - Get shop-wide customer analytics
    - POST /customers/refresh_segments/ - Recalculate all customer segments

    In development mode (DEBUG=True), authentication is bypassed.
    """

    serializer_class = CustomerProfileSerializer
    permission_classes = [IsShopActive]

    def get_shop(self):
        """Get the shop for this request, handling development mode."""
        if hasattr(self.request, "user") and self.request.user is not None:
            if isinstance(self.request.user, Shop):
                return self.request.user
            elif (
                hasattr(self.request.user, "is_authenticated")
                and self.request.user.is_authenticated
            ):
                return self.request.user

        # Development mode fallback
        if settings.DEBUG:
            return Shop.objects.first()

        return None

    def get_queryset(self):
        """Filter customers by the authenticated shop."""
        shop = self.get_shop()
        if not shop:
            return CustomerProfile.objects.none()

        return (
            CustomerProfile.objects.filter(shop=shop)
            .select_related("shop")
            .prefetch_related("purchases")
        )

    def list(self, request, *args, **kwargs):
        """
        List customers with optional filtering.

        Query parameters:
        - segment: Filter by customer segment
        - days_since_last_purchase: Filter by days since last purchase (gte)
        - sort_by: Sort field (default: -total_spent)
        """
        queryset = self.get_queryset()

        # Filter by segment
        segment = request.query_params.get("segment")
        if segment:
            queryset = queryset.filter(customer_segment=segment)

        # Filter by days since last purchase
        days_since = request.query_params.get("days_since_last_purchase")
        if days_since:
            queryset = queryset.filter(days_since_last_purchase__gte=int(days_since))

        # Sort
        sort_by = request.query_params.get("sort_by", "-total_spent")
        queryset = queryset.order_by(sort_by)

        # Paginate
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"])
    def segments(self, request):
        """
        Get customer segmentation summary.

        Returns segment distribution with counts and metrics.
        """
        shop = self.get_shop()
        if not shop:
            return Response(
                {"error": "No shop available"}, status=status.HTTP_400_BAD_REQUEST
            )

        segments = (
            CustomerProfile.objects.filter(shop=shop)
            .values("customer_segment")
            .annotate(
                count=Count("id"),
                total_revenue=Sum("total_spent"),
                avg_order_value=Avg("average_order_value"),
            )
            .order_by("-total_revenue")
        )

        serializer = CustomerSegmentSummarySerializer(segments, many=True)

        return Response(
            {
                "segments": serializer.data,
                "total_customers": CustomerProfile.objects.filter(shop=shop).count(),
            }
        )

    @action(detail=True, methods=["get"])
    def purchase_history(self, request, pk=None):
        """
        Get customer purchase history.

        Returns detailed purchase history for a specific customer with pagination.
        """
        customer = self.get_object()
        purchases_queryset = customer.purchases.all().order_by("-order_date")

        # Paginate purchase history
        page = self.paginate_queryset(purchases_queryset)
        if page is not None:
            serializer = CustomerPurchaseHistorySerializer(page, many=True)
            return self.get_paginated_response(
                {
                    "customer": CustomerProfileSerializer(customer).data,
                    "purchases": serializer.data,
                    "total_purchases": purchases_queryset.count(),
                }
            )

        # Fallback for no pagination
        purchases = purchases_queryset[:50]
        return Response(
            {
                "customer": CustomerProfileSerializer(customer).data,
                "purchases": CustomerPurchaseHistorySerializer(
                    purchases, many=True
                ).data,
                "total_purchases": purchases_queryset.count(),
            }
        )

    @action(detail=False, methods=["get"])
    def analytics(self, request):
        """
        Get shop-wide customer analytics.

        Returns comprehensive analytics and insights including:
        - Total customers by segment
        - Revenue metrics
        - Customer lifetime value
        - Churn analysis
        """
        shop = self.get_shop()
        if not shop:
            return Response(
                {"error": "No shop available"}, status=status.HTTP_400_BAD_REQUEST
            )

        service = CustomerBehaviorService(shop)
        analytics = service.analyze_shop_customers()

        return Response(analytics)

    @action(detail=False, methods=["post"])
    def refresh_segments(self, request):
        """
        Recalculate segments for all customers.

        Useful after changing segmentation rules or importing new data.
        """
        shop = self.get_shop()
        if not shop:
            return Response(
                {"error": "No shop available"}, status=status.HTTP_400_BAD_REQUEST
            )

        customers = CustomerProfile.objects.filter(shop=shop)

        service = CustomerBehaviorService(shop)
        updated_count = 0

        for customer in customers:
            old_segment = customer.customer_segment
            service.calculate_customer_segment(customer)
            if customer.customer_segment != old_segment:
                updated_count += 1

        logger.info(
            f"Refreshed segments for {customers.count()} customers, "
            f"{updated_count} changed"
        )

        return Response(
            {
                "message": "Segments refreshed",
                "total_customers": customers.count(),
                "updated": updated_count,
            }
        )
