"""
Real-time customer behavior tracking via Shopify Web Pixels.
"""

from django.db import models
from django.utils import timezone
from common.models import BaseModel
from store.models import Shop


class CustomerSession(BaseModel):
    """
    Track real-time customer browsing sessions.

    Captures detailed session behavior including:
    - Page views and navigation paths
    - Product interactions
    - Cart activity
    - Purchase intent signals
    """

    shop = models.ForeignKey(
        Shop, on_delete=models.CASCADE, related_name="customer_sessions"
    )
    session_id = models.CharField(
        max_length=100, db_index=True, help_text="Browser session ID"
    )
    customer_id = models.CharField(
        max_length=64,
        blank=True,
        null=True,
        db_index=True,
        help_text="Shopify customer ID if logged in",
    )
    customer_email = models.EmailField(blank=True, null=True)

    # Session tracking
    started_at = models.DateTimeField(auto_now_add=True)
    last_activity = models.DateTimeField(auto_now=True)
    session_duration = models.IntegerField(default=0, help_text="Duration in seconds")

    # Behavior metrics
    page_views = models.IntegerField(default=0)
    products_viewed = models.JSONField(
        default=list, help_text="List of product IDs viewed"
    )
    cart_items = models.JSONField(default=list, help_text="Current cart state")
    total_cart_value = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    # Intent signals
    search_queries = models.JSONField(default=list, help_text="Search terms used")
    collections_browsed = models.JSONField(default=list, help_text="Collections viewed")
    abandoned_cart = models.BooleanField(default=False)

    # Customer journey tracking
    journey_path = models.JSONField(
        default=list, help_text="Page flow: [{url, timestamp, duration_seconds}]"
    )
    exit_page = models.CharField(
        max_length=500, blank=True, help_text="Last page before leaving"
    )
    avg_time_per_page = models.IntegerField(
        default=0, help_text="Average seconds per page"
    )

    # Real-time behavioral segmentation
    SEGMENT_CHOICES = [
        ("high_intent", "High Intent Buyer"),
        ("window_shopper", "Window Shopper"),
        ("cart_abandoner", "Cart Abandoner"),
        ("power_user", "Power User"),
        ("first_visit", "First Time Visitor"),
        ("returning", "Returning Customer"),
    ]
    customer_segment = models.CharField(
        max_length=20,
        choices=SEGMENT_CHOICES,
        default="first_visit",
        db_index=True,
        help_text="Real-time behavioral segment",
    )
    intent_score = models.FloatField(
        default=0, help_text="0-100 score indicating purchase intent"
    )

    # Device & source
    device_type = models.CharField(
        max_length=20, blank=True, help_text="mobile, desktop, tablet"
    )
    user_agent = models.TextField(blank=True)
    referrer = models.URLField(blank=True, max_length=500)
    utm_source = models.CharField(max_length=100, blank=True)
    utm_campaign = models.CharField(max_length=100, blank=True)

    class Meta:
        db_table = "customer_sessions"
        indexes = [
            models.Index(fields=["shop", "session_id"]),
            models.Index(fields=["shop", "is_active", "-last_activity"]),
            models.Index(fields=["customer_id"]),
        ]
        ordering = ["-last_activity"]

    def __str__(self):
        email_display = self.customer_email or "Anonymous"
        return f"Session {self.session_id[:8]} - {email_display}"

    def mark_inactive(self):
        """Mark session as inactive after timeout."""
        self.is_active = False
        self.session_duration = int((timezone.now() - self.started_at).total_seconds())

        # Set exit page from journey path
        if self.journey_path:
            self.exit_page = self.journey_path[-1].get("url", "")

        self.save(update_fields=["is_active", "session_duration", "exit_page"])

    def calculate_intent_score(self):
        """
        Calculate purchase intent score based on behavior signals.

        Returns:
            int: Score from 0-100 indicating purchase intent
        """
        score = 0

        # Base engagement (0-30 points)
        if self.page_views > 0:
            score += min(self.page_views * 2, 20)  # Max 20 points
        if len(self.products_viewed) > 0:
            score += min(len(self.products_viewed) * 5, 30)  # Max 30 points

        # Cart activity (0-40 points)
        if len(self.cart_items) > 0:
            score += 20
            if self.total_cart_value > 50:
                score += 20

        # Search/collection browsing (0-15 points)
        if len(self.search_queries) > 0:
            score += 10
        if len(self.collections_browsed) > 0:
            score += 5

        # Time spent (0-15 points)
        if self.avg_time_per_page > 30:
            score += 10
        if self.session_duration > 180:  # 3+ minutes
            score += 5

        return min(score, 100)

    def update_segment(self):
        """Update customer segment based on current behavior."""
        self.intent_score = self.calculate_intent_score()

        # Segmentation logic
        if self.customer_id and self.page_views > 5:
            self.customer_segment = "power_user"
        elif len(self.cart_items) > 0 and not self.is_active:
            self.customer_segment = "cart_abandoner"
        elif self.intent_score >= 70:
            self.customer_segment = "high_intent"
        elif self.page_views > 5 and len(self.cart_items) == 0:
            self.customer_segment = "window_shopper"
        elif self.customer_id:
            self.customer_segment = "returning"
        else:
            self.customer_segment = "first_visit"

        self.save(update_fields=["customer_segment", "intent_score"])


class PixelEvent(BaseModel):
    """
    Track individual pixel events in real-time.

    Captures granular user interactions for analytics and personalization.
    """

    EVENT_TYPES = [
        ("page_view", "Page View"),
        ("product_view", "Product View"),
        ("collection_view", "Collection View"),
        ("search", "Search"),
        ("add_to_cart", "Add to Cart"),
        ("remove_from_cart", "Remove from Cart"),
        ("checkout_started", "Checkout Started"),
        ("checkout_completed", "Checkout Completed"),
        ("payment_info_submitted", "Payment Info Submitted"),
    ]

    session = models.ForeignKey(
        CustomerSession, on_delete=models.CASCADE, related_name="events"
    )
    event_type = models.CharField(max_length=30, choices=EVENT_TYPES, db_index=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    # Product event data
    product_id = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    product_title = models.CharField(max_length=255, blank=True, null=True)
    product_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    variant_id = models.CharField(max_length=64, blank=True, null=True)

    # Collection event data
    collection_id = models.CharField(max_length=64, blank=True, null=True)
    collection_title = models.CharField(max_length=255, blank=True, null=True)

    # Search event data
    search_query = models.CharField(max_length=255, blank=True, null=True)

    # Cart event data
    cart_total = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    cart_item_count = models.IntegerField(null=True, blank=True)

    # Checkout data
    checkout_token = models.CharField(max_length=100, blank=True, null=True)
    order_id = models.CharField(max_length=64, blank=True, null=True)

    # Raw event data for advanced analysis
    raw_data = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "pixel_events"
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["session", "-timestamp"]),
            models.Index(fields=["event_type", "-timestamp"]),
            models.Index(fields=["product_id", "-timestamp"]),
        ]

    def __str__(self):
        return f"{self.event_type} - {self.timestamp.strftime('%H:%M:%S')}"


class ProductInteraction(BaseModel):
    """
    Aggregate product interaction data for bundling recommendations.

    Tracks conversion funnel metrics and co-purchase patterns.
    """

    shop = models.ForeignKey(
        Shop, on_delete=models.CASCADE, related_name="product_interactions"
    )
    product_id = models.CharField(max_length=64, db_index=True)
    product_title = models.CharField(max_length=255)

    # Interaction metrics
    view_count = models.IntegerField(default=0)
    add_to_cart_count = models.IntegerField(default=0)
    purchase_count = models.IntegerField(default=0)

    # Conversion metrics
    view_to_cart_rate = models.FloatField(default=0, help_text="Add to cart / Views")
    cart_to_purchase_rate = models.FloatField(
        default=0, help_text="Purchases / Add to cart"
    )
    overall_conversion_rate = models.FloatField(
        default=0, help_text="Purchases / Views"
    )

    # Time-based metrics
    avg_time_on_page = models.IntegerField(
        default=0, help_text="Average seconds on product page"
    )

    # Co-purchase patterns (for bundling)
    frequently_bought_together = models.JSONField(
        default=list, help_text="List of {product_id, count, title} purchased together"
    )
    frequently_viewed_together = models.JSONField(
        default=list, help_text="List of products viewed in same session"
    )

    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "product_interactions"
        unique_together = ["shop", "product_id"]
        indexes = [
            models.Index(fields=["shop", "-view_count"]),
            models.Index(fields=["shop", "-overall_conversion_rate"]),
        ]

    def __str__(self):
        rate = self.overall_conversion_rate * 100
        return f"{self.product_title} - {rate:.1f}% conversion"

    def update_metrics(self):
        """Recalculate conversion rates based on current counts."""
        if self.view_count > 0:
            self.view_to_cart_rate = self.add_to_cart_count / self.view_count
            self.overall_conversion_rate = self.purchase_count / self.view_count

        if self.add_to_cart_count > 0:
            self.cart_to_purchase_rate = self.purchase_count / self.add_to_cart_count

        self.save(
            update_fields=[
                "view_to_cart_rate",
                "cart_to_purchase_rate",
                "overall_conversion_rate",
                "last_updated",
            ]
        )


class RealTimeBundleRecommendation(BaseModel):
    """
    Generate and track bundle recommendations based on current cart/browsing.

    Real-time product bundling suggestions with performance tracking.
    """

    shop = models.ForeignKey(
        Shop, on_delete=models.CASCADE, related_name="bundle_recommendations"
    )
    session = models.ForeignKey(
        CustomerSession, on_delete=models.CASCADE, related_name="bundle_recommendations"
    )

    # Trigger product (what's in cart or being viewed)
    trigger_product_id = models.CharField(max_length=64)
    trigger_product_title = models.CharField(max_length=255)

    # Recommended bundle items
    recommended_products = models.JSONField(
        help_text="List of {product_id, title, price, confidence_score, reason}"
    )

    # Bundle offer details
    bundle_discount_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=10
    )
    estimated_bundle_value = models.DecimalField(max_digits=10, decimal_places=2)
    estimated_savings = models.DecimalField(max_digits=10, decimal_places=2)

    # Performance tracking
    was_shown = models.BooleanField(default=False)
    shown_at = models.DateTimeField(null=True, blank=True)
    was_clicked = models.BooleanField(default=False)
    was_accepted = models.BooleanField(default=False)
    accepted_at = models.DateTimeField(null=True, blank=True)

    # Recommendation metadata
    confidence_score = models.FloatField(
        help_text="0-1 score of recommendation quality"
    )
    algorithm_used = models.CharField(
        max_length=50,
        help_text="collaborative_filtering, frequently_bought_together, etc.",
    )

    class Meta:
        db_table = "realtime_bundle_recommendations"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["session", "-created_at"]),
            models.Index(fields=["shop", "-confidence_score"]),
        ]

    def __str__(self):
        confidence = self.confidence_score * 100
        return f"Bundle for {self.trigger_product_title} ({confidence:.0f}% confidence)"
