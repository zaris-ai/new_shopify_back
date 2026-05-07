"""
Customer Analytics API Views

Uses existing services:
- CustomerBehaviorService (store.services) - Customer segmentation, RFM, recommendations
- CustomerProfile model (store.models) - Customer data and metrics
- PixelTrackingService - Real-time customer behavior
"""

from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from datetime import datetime, timedelta
from django.utils import timezone
from django.db.models import Sum, Count, Avg

from store.authentication import ShopifyAuthentication
from store.permissions import IsShopActive
from store.models import CustomerProfile, CustomerPurchaseHistory
from store.services.customer_behavior_service import CustomerBehaviorService


class CustomerSegmentsView(APIView):
    """Get customer segmentation analysis."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Customer Segments",
        description="Analyze customer base by behavioral segments (VIP, Loyal, At-Risk, etc.)",
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE),
            OpenApiParameter("end_date", OpenApiTypes.DATE),
        ],
        tags=["Customer Analytics"],
    )
    def get(self, request):
        shop = request.user  # ShopifyAuthentication sets request.user to Shop instance

        customers = CustomerProfile.objects.filter(shop=shop)

        # Get segment counts and metrics
        segments_data = []
        segment_choices = CustomerProfile.CUSTOMER_SEGMENTS

        for segment_code, segment_label in segment_choices:
            segment_customers = customers.filter(customer_segment=segment_code)
            customer_count = segment_customers.count()

            if customer_count == 0:
                continue

            # Calculate metrics
            total_revenue = float(
                segment_customers.aggregate(total=Sum("total_spent"))["total"] or 0
            )
            avg_order_value = float(
                segment_customers.aggregate(avg=Avg("average_order_value"))["avg"] or 0
            )
            avg_clv = (
                float(segment_customers.aggregate(avg=Avg("total_spent"))["avg"] or 0)
                * 1.5
            )

            # Calculate retention rate
            repeat_customers = segment_customers.filter(total_orders__gte=2).count()
            retention_rate = (
                (repeat_customers / customer_count * 100) if customer_count > 0 else 0
            )

            segments_data.append(
                {
                    "segment": segment_code,
                    "label": segment_label,
                    "customer_count": customer_count,
                    "total_revenue": total_revenue,
                    "avg_order_value": round(avg_order_value, 2),
                    "avg_clv": round(avg_clv, 2),
                    "retention_rate": round(retention_rate, 2),
                }
            )

        # Calculate totals
        total_customers = sum(s["customer_count"] for s in segments_data)
        total_revenue = sum(s["total_revenue"] for s in segments_data)

        for segment in segments_data:
            segment["percentage"] = round(
                (
                    (segment["customer_count"] / total_customers * 100)
                    if total_customers > 0
                    else 0
                ),
                2,
            )
            segment["revenue_percentage"] = round(
                (
                    (segment["total_revenue"] / total_revenue * 100)
                    if total_revenue > 0
                    else 0
                ),
                2,
            )

        return Response(
            {
                "summary": {
                    "total_customers": total_customers,
                    "total_revenue": total_revenue,
                },
                "segments": segments_data,
            },
            status=status.HTTP_200_OK,
        )


class PersonaAnalysisView(APIView):
    """Get customer persona analysis with behavioral insights."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Customer Persona Analysis",
        description="Deep dive into customer personas with characteristics and recommendations",
        tags=["Customer Analytics"],
    )
    def get(self, request):
        shop = request.user  # ShopifyAuthentication sets request.user to Shop instance

        # Use CustomerBehaviorService for persona analysis
        behavior_service = CustomerBehaviorService(shop)
        insights = behavior_service.analyze_shop_customers()

        customers = CustomerProfile.objects.filter(shop=shop)
        personas = []

        for segment_code, segment_label in CustomerProfile.CUSTOMER_SEGMENTS:
            segment_customers = customers.filter(customer_segment=segment_code)

            if segment_customers.count() == 0:
                continue

            # Aggregate characteristics
            avg_orders = (
                segment_customers.aggregate(avg=Avg("total_orders"))["avg"] or 0
            )
            avg_spent = segment_customers.aggregate(avg=Avg("total_spent"))["avg"] or 0
            avg_aov = (
                segment_customers.aggregate(avg=Avg("average_order_value"))["avg"] or 0
            )

            # Generate recommendations based on segment
            recommendations = []
            if segment_code == "vip":
                recommendations = [
                    "Send exclusive offers",
                    "Premium product recommendations",
                    "VIP support",
                ]
            elif segment_code == "at_risk":
                recommendations = [
                    "Win-back campaign",
                    "Special discount",
                    "Request feedback",
                ]
            elif segment_code == "new":
                recommendations = [
                    "Welcome series",
                    "First-time buyer discount",
                    "Product education",
                ]

            personas.append(
                {
                    "persona": segment_code,
                    "label": segment_label,
                    "characteristics": {
                        "avg_orders": round(avg_orders, 1),
                        "avg_spent": round(float(avg_spent), 2),
                        "avg_aov": round(float(avg_aov), 2),
                    },
                    "recommendations": recommendations,
                }
            )

        return Response({"personas": personas}, status=status.HTTP_200_OK)


class RetentionAnalysisView(APIView):
    """Get customer retention and churn analysis."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get Retention Analysis",
        description="Analyze customer retention, churn, and cohort performance",
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE),
            OpenApiParameter("end_date", OpenApiTypes.DATE),
        ],
        tags=["Customer Analytics"],
    )
    def get(self, request):
        shop = request.user  # ShopifyAuthentication sets request.user to Shop instance

        customers = CustomerProfile.objects.filter(shop=shop)

        # Calculate repeat purchase rate
        total_customers = customers.count()
        repeat_customers = customers.filter(total_orders__gte=2).count()
        repeat_purchase_rate = (
            (repeat_customers / total_customers * 100) if total_customers > 0 else 0
        )

        # Calculate churn (customers who haven't purchased in 180+ days)
        churned_customers = customers.filter(days_since_last_purchase__gte=180).count()
        churn_rate = (
            (churned_customers / total_customers * 100) if total_customers > 0 else 0
        )
        retention_rate = 100 - churn_rate

        # Calculate average customer lifetime
        avg_lifetime = (
            customers.aggregate(avg=Avg("days_since_last_purchase"))["avg"] or 0
        )
        avg_lifetime_months = avg_lifetime / 30 if avg_lifetime > 0 else 0

        return Response(
            {
                "summary": {
                    "repeat_purchase_rate": round(repeat_purchase_rate, 2),
                    "retention_rate": round(retention_rate, 2),
                    "churn_rate": round(churn_rate, 2),
                    "avg_customer_lifetime_months": round(avg_lifetime_months, 2),
                    "total_customers": total_customers,
                    "repeat_customers": repeat_customers,
                    "churned_customers": churned_customers,
                }
            },
            status=status.HTTP_200_OK,
        )


class CLVAnalysisView(APIView):
    """Get Customer Lifetime Value analysis."""

    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    @extend_schema(
        summary="Get CLV Analysis",
        description="Analyze Customer Lifetime Value distribution and top customers",
        tags=["Customer Analytics"],
    )
    def get(self, request):
        shop = request.user  # ShopifyAuthentication sets request.user to Shop instance

        customers = CustomerProfile.objects.filter(shop=shop)

        # Calculate CLV for each customer (using lifetime_value property)
        clv_data = []
        for customer in customers:
            clv = customer.lifetime_value
            clv_data.append(
                {
                    "customer_id": customer.shopify_customer_id,
                    "email": customer.email,
                    "clv": clv,
                    "segment": customer.customer_segment,
                }
            )

        # Sort by CLV
        clv_data.sort(key=lambda x: x["clv"], reverse=True)

        # Calculate summary
        total_clv = sum(c["clv"] for c in clv_data)
        avg_clv = total_clv / len(clv_data) if clv_data else 0
        median_clv = clv_data[len(clv_data) // 2]["clv"] if clv_data else 0

        # Distribution (Low: <$100, Medium: $100-$500, High: >$500)
        low_clv = [c for c in clv_data if c["clv"] < 100]
        medium_clv = [c for c in clv_data if 100 <= c["clv"] < 500]
        high_clv = [c for c in clv_data if c["clv"] >= 500]

        total_customers = len(clv_data)

        distribution = [
            {
                "range": "low",
                "min": 0,
                "max": 100,
                "customer_count": len(low_clv),
                "percentage": round(
                    (
                        (len(low_clv) / total_customers * 100)
                        if total_customers > 0
                        else 0
                    ),
                    2,
                ),
            },
            {
                "range": "medium",
                "min": 100,
                "max": 500,
                "customer_count": len(medium_clv),
                "percentage": round(
                    (
                        (len(medium_clv) / total_customers * 100)
                        if total_customers > 0
                        else 0
                    ),
                    2,
                ),
            },
            {
                "range": "high",
                "min": 500,
                "max": None,
                "customer_count": len(high_clv),
                "percentage": round(
                    (
                        (len(high_clv) / total_customers * 100)
                        if total_customers > 0
                        else 0
                    ),
                    2,
                ),
            },
        ]

        return Response(
            {
                "summary": {
                    "total_clv": round(total_clv, 2),
                    "avg_clv": round(avg_clv, 2),
                    "median_clv": round(median_clv, 2),
                },
                "distribution": distribution,
                "top_customers": clv_data[:50],  # Top 50 customers
            },
            status=status.HTTP_200_OK,
        )
