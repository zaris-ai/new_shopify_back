"""
Serializers for customer analytics.
"""

from rest_framework import serializers
from store.models import CustomerProfile, CustomerPurchaseHistory


class CustomerProfileSerializer(serializers.ModelSerializer):
    """Serializer for customer profile."""

    lifetime_value = serializers.SerializerMethodField()

    class Meta:
        model = CustomerProfile
        fields = [
            "id",
            "shopify_customer_id",
            "email",
            "first_name",
            "last_name",
            "total_orders",
            "total_spent",
            "average_order_value",
            "customer_segment",
            "days_since_last_purchase",
            "lifetime_value",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_lifetime_value(self, obj):
        """Get lifetime value as float."""
        return obj.lifetime_value


class CustomerPurchaseHistorySerializer(serializers.ModelSerializer):
    """Serializer for customer purchase history."""

    customer_email = serializers.EmailField(source="customer.email", read_only=True)

    class Meta:
        model = CustomerPurchaseHistory
        fields = [
            "id",
            "shopify_order_id",
            "customer_email",
            "order_date",
            "order_total",
            "discount_code_used",
            "discount_amount",
            "products_purchased",
            "categories_purchased",
            "fulfillment_status",
            "is_cancelled",
            "is_refunded",
            "created_at",
        ]
        read_only_fields = fields


class CustomerSegmentSummarySerializer(serializers.Serializer):
    """Serializer for customer segment summary statistics."""

    customer_segment = serializers.CharField()
    count = serializers.IntegerField()
    total_revenue = serializers.DecimalField(max_digits=10, decimal_places=2)
    avg_order_value = serializers.DecimalField(max_digits=10, decimal_places=2)


class CustomerInsightsSerializer(serializers.Serializer):
    """Serializer for customer insights and recommendations."""

    customer_id = serializers.IntegerField()
    email = serializers.EmailField()
    segment = serializers.CharField()
    total_spent = serializers.DecimalField(max_digits=10, decimal_places=2)
    total_orders = serializers.IntegerField()
    days_since_last_purchase = serializers.IntegerField()

    # Recommendations
    recommended_products = serializers.ListField(child=serializers.DictField())
    cross_sell_opportunities = serializers.ListField(child=serializers.DictField())

    # Insights
    purchase_frequency = serializers.CharField()
    risk_level = serializers.CharField()
    next_action = serializers.CharField()
