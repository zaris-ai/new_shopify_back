"""
Product recommendation views for customers.
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.conf import settings

from store.models import CustomerProfile, Shop
from store.authentication import ShopifyAuthentication
from store.permissions import IsShopActive
from store.services.customer_behavior_service import CustomerBehaviorService

import logging

logger = logging.getLogger(__name__)


class BaseRecommendationView(APIView):
    """Base view for recommendation endpoints."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    def get_shop(self):
        """Get the shop for this request."""
        if hasattr(self.request, "user") and isinstance(self.request.user, Shop):
            return self.request.user

        if settings.DEBUG:
            return Shop.objects.first()

        return None

    def get_customer(self, customer_id):
        """Get customer by ID and shop."""
        shop = self.get_shop()
        if not shop:
            return None

        try:
            return CustomerProfile.objects.get(id=customer_id, shop=shop)
        except CustomerProfile.DoesNotExist:
            return None


class ProductRecommendationView(BaseRecommendationView):
    """
    Get product recommendations for a specific customer.

    Returns personalized product suggestions based on:
    - Collaborative filtering
    - Customer preferences
    - Purchase history

    GET /customers/{id}/recommendations/
    """

    def get(self, request, customer_id):
        customer = self.get_customer(customer_id)
        if not customer:
            return Response(
                {"error": "Customer not found"}, status=status.HTTP_404_NOT_FOUND
            )

        service = CustomerBehaviorService(customer.shop)
        recommendations = service.get_recommended_products_for_customer(customer)

        return Response(
            {
                "customer": {
                    "id": customer.id,
                    "email": customer.email,
                    "segment": customer.customer_segment,
                },
                "recommendations": recommendations,
                "total": len(recommendations),
            }
        )


class CrossSellView(BaseRecommendationView):
    """
    Get cross-sell recommendations for a customer and product.
    "Customers who bought X also bought..."

    Query params:
    - product_id: Product ID to find cross-sells for (required)

    GET /customers/{id}/cross-sell/?product_id=123
    """

    def get(self, request, customer_id):
        customer = self.get_customer(customer_id)
        if not customer:
            return Response(
                {"error": "Customer not found"}, status=status.HTTP_404_NOT_FOUND
            )

        product_id = request.query_params.get("product_id")
        if not product_id:
            return Response(
                {"error": "product_id is required"}, status=status.HTTP_400_BAD_REQUEST
            )

        service = CustomerBehaviorService(customer.shop)
        recommendations = service.get_cross_sell_recommendations(customer, product_id)

        return Response(
            {
                "customer": {
                    "id": customer.id,
                    "email": customer.email,
                },
                "product_id": product_id,
                "recommendations": recommendations,
                "total": len(recommendations),
            }
        )


class TrendingProductsView(BaseRecommendationView):
    """
    Get trending products in customer's segment.

    Query params:
    - days: Number of days to analyze (default 30)

    GET /customers/{id}/trending/?days=30
    """

    def get(self, request, customer_id):
        customer = self.get_customer(customer_id)
        if not customer:
            return Response(
                {"error": "Customer not found"}, status=status.HTTP_404_NOT_FOUND
            )

        days = int(request.query_params.get("days", 30))

        service = CustomerBehaviorService(customer.shop)
        recommendations = service.get_trending_products(customer, days)

        return Response(
            {
                "customer": {
                    "id": customer.id,
                    "email": customer.email,
                    "segment": customer.customer_segment,
                },
                "period_days": days,
                "recommendations": recommendations,
                "total": len(recommendations),
            }
        )


class ReplenishmentView(BaseRecommendationView):
    """
    Get replenishment recommendations for customer.
    Products they bought before and might need to reorder.

    GET /customers/{id}/replenishment/
    """

    def get(self, request, customer_id):
        customer = self.get_customer(customer_id)
        if not customer:
            return Response(
                {"error": "Customer not found"}, status=status.HTTP_404_NOT_FOUND
            )

        service = CustomerBehaviorService(customer.shop)
        recommendations = service.get_replenishment_recommendations(customer)

        return Response(
            {
                "customer": {
                    "id": customer.id,
                    "email": customer.email,
                    "total_orders": customer.total_orders,
                },
                "recommendations": recommendations,
                "total": len(recommendations),
            }
        )
