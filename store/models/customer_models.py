"""
CustomerProfile and CustomerPurchaseHistory models - track customer behavior and purchases.
"""

from django.db import models
from decimal import Decimal
from common.models import BaseModel
from .shop_models import Shop


class CustomerProfile(BaseModel):
    """
    Track customer purchase behavior and preferences for personalization and segmentation.

    Attributes:
        shop: Foreign key to Shop
        shopify_customer_id: Shopify customer ID
        email: Customer email address
        first_name: Customer first name
        last_name: Customer last name
        total_orders: Total number of orders placed
        total_spent: Total amount spent
        average_order_value: Average order value
        last_order_date: Date of most recent order
        first_order_date: Date of first order
        days_since_last_purchase: Days since last purchase (for RFM analysis)
        purchase_frequency: Orders per month
        customer_segment: Segmentation category (VIP, loyal, at_risk, etc.)
        preferred_categories: List of preferred product categories
        preferred_price_range: Min/max price preferences
        discount_sensitivity: 0-1 scale of price sensitivity
        tags: Custom merchant labels
        accepts_marketing: Marketing opt-in status
    """

    shop = models.ForeignKey(
        Shop,
        on_delete=models.CASCADE,
        related_name="customers",
        help_text="Shop this customer belongs to",
    )
    shopify_customer_id = models.CharField(
        max_length=128, db_index=True, help_text="Shopify customer ID"
    )
    email = models.EmailField(
        db_index=True, 
        null=True, 
        blank=True, 
        help_text="Customer email address (optional - some customers may not have email)"
    )
    first_name = models.CharField(
        max_length=100, blank=True, help_text="Customer first name"
    )
    last_name = models.CharField(
        max_length=100, blank=True, help_text="Customer last name"
    )

    # Behavior Metrics (RFM Analysis)
    total_orders = models.IntegerField(
        default=0, db_index=True, help_text="Total number of orders (Frequency)"
    )
    total_spent = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        db_index=True,
        help_text="Total amount spent (Monetary)",
    )
    average_order_value = models.DecimalField(
        max_digits=10, decimal_places=2, default=0, help_text="Average order value"
    )
    last_order_date = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Date of most recent order (Recency)",
    )
    first_order_date = models.DateTimeField(
        null=True, blank=True, help_text="Date of first order"
    )

    # Engagement Metrics
    days_since_last_purchase = models.IntegerField(
        default=0, db_index=True, help_text="Days since last purchase"
    )
    purchase_frequency = models.FloatField(default=0, help_text="Orders per month")

    # Segmentation
    CUSTOMER_SEGMENTS = [
        ("vip", "VIP - High Value"),
        ("loyal", "Loyal - Regular Buyer"),
        ("at_risk", "At Risk - No Recent Purchase"),
        ("new", "New Customer"),
        ("one_time", "One-Time Buyer"),
        ("churned", "Churned"),
    ]
    customer_segment = models.CharField(
        max_length=50,
        choices=CUSTOMER_SEGMENTS,
        default="new",
        db_index=True,
        help_text="Customer segmentation category",
    )

    # Preferences (learned from behavior)
    preferred_categories = models.JSONField(
        default=list, blank=True, help_text="List of preferred product categories"
    )
    preferred_price_range = models.JSONField(
        default=dict, blank=True, help_text="Min/max price preferences"
    )
    discount_sensitivity = models.FloatField(
        default=0.5, help_text="0-1 scale, how price-sensitive is this customer"
    )

    # Additional customer data
    tags = models.JSONField(
        default=list, blank=True, help_text="Custom merchant labels for customer"
    )
    accepts_marketing = models.BooleanField(
        default=True, help_text="Customer opted in for marketing"
    )

    class Meta:
        db_table = "customer_profiles"
        verbose_name = "Customer Profile"
        verbose_name_plural = "Customer Profiles"
        ordering = ["-total_spent"]
        unique_together = [["shop", "shopify_customer_id"]]
        indexes = [
            models.Index(
                fields=["shop", "customer_segment"], name="cust_shop_segment_idx"
            ),
            models.Index(fields=["shop", "email"], name="cust_shop_email_idx"),
            models.Index(fields=["shop", "-total_spent"], name="cust_shop_value_idx"),
            models.Index(
                fields=["shop", "-last_order_date"], name="cust_shop_recency_idx"
            ),
            models.Index(
                fields=["shop", "total_orders"], name="cust_shop_frequency_idx"
            ),
            models.Index(
                fields=["days_since_last_purchase"], name="cust_recency_days_idx"
            ),
        ]

    def __str__(self) -> str:
        name = f"{self.first_name} {self.last_name}".strip() or self.email
        return f"{name} ({self.customer_segment})"

    @property
    def full_name(self) -> str:
        """Get customer's full name."""
        return f"{self.first_name} {self.last_name}".strip() or "Unknown"

    @property
    def is_vip(self) -> bool:
        """Check if customer qualifies as VIP."""
        return self.total_spent >= 1000 and self.total_orders >= 10

    @property
    def is_at_risk(self) -> bool:
        """Check if customer is at risk of churning."""
        return self.days_since_last_purchase > 90 and self.total_orders > 1

    @property
    def is_new_customer(self) -> bool:
        """Check if customer is new (first order within 30 days)."""
        return self.total_orders == 1 and self.days_since_last_purchase <= 30

    @property
    def lifetime_value(self) -> float:
        """
        Calculate Customer Lifetime Value (CLV).
        Formula: AOV * Purchase Frequency * 12 months
        """
        if self.purchase_frequency == 0:
            return float(self.total_spent)
        return float(self.average_order_value) * self.purchase_frequency * 12

    @property
    def shopify_admin_url(self) -> str:
        """Generate Shopify admin URL for this customer."""
        if self.shop and self.shop.shopify_domain:
            customer_id = (
                self.shopify_customer_id.split("/")[-1]
                if "/" in self.shopify_customer_id
                else self.shopify_customer_id
            )
            return f"https://{self.shop.shopify_domain}/admin/customers/{customer_id}"
        return ""

    def increment_orders(self, amount: Decimal):
        """Increment order count and total spent atomically."""
        self.__class__.objects.filter(pk=self.pk).update(
            total_orders=models.F("total_orders") + 1,
            total_spent=models.F("total_spent") + amount,
        )
        self.refresh_from_db(fields=["total_orders", "total_spent"])

    def update_segment(self):
        """Update customer segment based on behavior."""
        if self.is_vip:
            self.customer_segment = "vip"
        elif self.days_since_last_purchase > 180:
            self.customer_segment = "churned"
        elif self.is_at_risk:
            self.customer_segment = "at_risk"
        elif self.total_orders >= 3:
            self.customer_segment = "loyal"
        elif self.total_orders == 1:
            self.customer_segment = "one_time"
        else:
            self.customer_segment = "new"
        self.save(update_fields=["customer_segment"])


class CustomerPurchaseHistory(BaseModel):
    """
    Track individual purchases for pattern analysis and recommendations.

    Attributes:
        customer: Foreign key to CustomerProfile
        shopify_order_id: Shopify order ID
        order_number: Order name like #1001
        order_date: When order was placed
        order_total: Total order amount
        products_purchased: List of product data
        categories_purchased: List of categories
        discount_code_used: Discount code applied
        discount_amount: Discount amount
        fulfillment_status: Order fulfillment status
        fulfilled_at: When order was fulfilled
        is_cancelled: Order cancellation flag
        cancelled_at: When order was cancelled
        is_refunded: Order refund flag
        refunded_at: When order was refunded
    """

    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.CASCADE,
        related_name="purchases",
        help_text="Customer who made this purchase",
    )
    shopify_order_id = models.CharField(
        max_length=128, db_index=True, help_text="Shopify order ID"
    )
    order_number = models.CharField(
        max_length=64, blank=True, help_text="Order name like #1001"
    )

    order_date = models.DateTimeField(db_index=True, help_text="When order was placed")
    order_total = models.DecimalField(
        max_digits=12, decimal_places=2, help_text="Total order amount"
    )
    products_purchased = models.JSONField(
        default=list, help_text="List of product data (id, title, price, quantity)"
    )
    categories_purchased = models.JSONField(
        default=list, help_text="List of product categories in order"
    )
    discount_code_used = models.CharField(
        max_length=100, blank=True, help_text="Discount code applied to order"
    )
    discount_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0, help_text="Discount amount applied"
    )

    # Order status tracking
    fulfillment_status = models.CharField(
        max_length=20, blank=True, default="", help_text="fulfilled, partial, null"
    )
    fulfilled_at = models.DateTimeField(
        null=True, blank=True, help_text="When order was fulfilled"
    )

    is_cancelled = models.BooleanField(default=False, help_text="Order cancelled flag")
    cancelled_at = models.DateTimeField(
        null=True, blank=True, help_text="When order was cancelled"
    )

    is_refunded = models.BooleanField(default=False, help_text="Order refunded flag")
    refunded_at = models.DateTimeField(
        null=True, blank=True, help_text="When order was refunded"
    )

    is_test = models.BooleanField(
        default=False, 
        db_index=True, 
        help_text="Test order flag (should be filtered out)"
    )

    # Financial status from Shopify (PAID, REFUNDED, PARTIALLY_REFUNDED, etc.)
    financial_status = models.CharField(
        max_length=50, blank=True, default="", help_text="Shopify financial status"
    )
    # Currency code (e.g., USD, EUR)
    currency = models.CharField(
        max_length=10, blank=True, default="", help_text="Order currency code"
    )

    class Meta:
        db_table = "customer_purchase_history"
        verbose_name = "Customer Purchase"
        verbose_name_plural = "Customer Purchase History"
        ordering = ["-order_date"]
        # Prevent duplicate orders per customer (shop-scoped via customer FK)
        unique_together = [["customer", "shopify_order_id"]]
        indexes = [
            models.Index(
                fields=["customer", "-order_date"], name="purchase_cust_date_idx"
            ),
            models.Index(fields=["shopify_order_id"], name="purchase_order_id_idx"),
            models.Index(
                fields=["customer", "is_cancelled"], name="purchase_cust_cancel_idx"
            ),
            models.Index(
                fields=["customer", "is_refunded"], name="purchase_cust_refund_idx"
            ),
            models.Index(
                fields=["customer", "is_test"], name="purchase_cust_test_idx"
            ),
        ]

    def __str__(self) -> str:
        return f"Order {self.order_number or self.shopify_order_id} - {self.customer.email}"

    @property
    def is_completed(self) -> bool:
        """Check if order is completed (fulfilled, not cancelled/refunded, not test)."""
        return (
            self.fulfillment_status == "fulfilled"
            and not self.is_cancelled
            and not self.is_refunded
            and not self.is_test
        )

    @property
    def used_discount(self) -> bool:
        """Check if customer used a discount code."""
        return bool(self.discount_code_used)

    @property
    def discount_percentage(self) -> float:
        """Calculate discount percentage."""
        if self.discount_amount > 0 and self.order_total > 0:
            original_total = self.order_total + self.discount_amount
            return float((self.discount_amount / original_total) * 100)
        return 0.0

    @property
    def product_count(self) -> int:
        """Get number of products in order."""
        return len(self.products_purchased)
