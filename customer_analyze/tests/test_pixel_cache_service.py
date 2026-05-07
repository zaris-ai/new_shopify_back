"""
Tests for pixel cache service.
"""

from decimal import Decimal
from django.test import TestCase
from django.core.cache import cache
from django.utils import timezone
from datetime import timedelta

from store.models import Shop
from customer_analyze.models import (
    CustomerSession,
    PixelEvent,
    ProductInteraction,
)
from customer_analyze.services.pixel_cache_service import (
    PixelCacheService,
    RealTimeAggregator,
)


class PixelCacheServiceTest(TestCase):
    """Test PixelCacheService caching functionality."""

    def setUp(self):
        """Create test shop and clear cache."""
        cache.clear()

        self.shop = Shop.objects.create(
            shopify_domain="test-pixel.myshopify.com",
            access_token="test_token",
            is_active=True,
        )

        self.cache_service = PixelCacheService(self.shop)

    def tearDown(self):
        """Clear cache after each test."""
        cache.clear()

    def test_get_active_sessions_cache_miss(self):
        """Test active sessions with cache miss."""
        # Create active sessions
        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_1",
            is_active=True,
            page_views=5,
            total_cart_value=Decimal("50.00"),
            cart_items=[{"id": "prod1"}],
        )

        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_2",
            is_active=True,
            page_views=3,
        )

        result = self.cache_service.get_active_sessions(30)

        self.assertEqual(result["count"], 2)
        self.assertEqual(len(result["sessions"]), 2)
        self.assertEqual(
            result["sessions"][0]["session_id"], "session_2"
        )  # Most recent first

    def test_get_active_sessions_cache_hit(self):
        """Test active sessions with cache hit."""
        # First call - cache miss
        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_1",
            is_active=True,
        )

        result1 = self.cache_service.get_active_sessions(30)

        # Create another session after caching
        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_2",
            is_active=True,
        )

        # Second call - should use cache (still showing only 1 session)
        result2 = self.cache_service.get_active_sessions(30)

        self.assertEqual(result1["count"], 1)
        self.assertEqual(result2["count"], 1)  # From cache, doesn't see new session

    def test_get_active_sessions_time_filter(self):
        """Test active sessions respects time filter."""
        # Create old session (2 hours ago - definitely outside 30 min window)
        old_session = CustomerSession.objects.create(
            shop=self.shop,
            session_id="old_session",
            is_active=True,
        )
        # Use update() to bypass auto_now field
        old_time = timezone.now() - timedelta(hours=2)
        CustomerSession.objects.filter(id=old_session.id).update(last_activity=old_time)

        # Create recent session (now - definitely inside 30 min window)
        recent_session = CustomerSession.objects.create(
            shop=self.shop,
            session_id="recent_session",
            is_active=True,
        )
        # Force recent time using update()
        recent_time = timezone.now()
        CustomerSession.objects.filter(id=recent_session.id).update(
            last_activity=recent_time
        )

        # Query for last 30 minutes (should only get recent)
        result = self.cache_service.get_active_sessions(30)

        # Should include recent session
        session_ids = [s["session_id"] for s in result["sessions"]]
        self.assertIn(
            "recent_session", session_ids, "Recent session should be in results"
        )
        # Should NOT include old session
        self.assertNotIn(
            "old_session", session_ids, "Old session should NOT be in results"
        )

    def test_get_hot_products_cache_miss(self):
        """Test hot products with cache miss."""
        # Create sessions and events
        session = CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_1",
        )

        PixelEvent.objects.create(
            session=session,
            event_type="product_view",
            product_id="prod_1",
            product_title="Laptop",
        )

        PixelEvent.objects.create(
            session=session,
            event_type="product_view",
            product_id="prod_1",
            product_title="Laptop",
        )

        PixelEvent.objects.create(
            session=session,
            event_type="add_to_cart",
            product_id="prod_1",
            product_title="Laptop",
        )

        result = self.cache_service.get_hot_products(1)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["product_id"], "prod_1")
        self.assertEqual(result[0]["views"], 2)
        self.assertEqual(result[0]["adds"], 1)

    def test_get_hot_products_cache_hit(self):
        """Test hot products with cache hit."""
        # Create events
        session = CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_1",
        )

        PixelEvent.objects.create(
            session=session,
            event_type="product_view",
            product_id="prod_1",
            product_title="Laptop",
        )

        # First call - cache miss
        result1 = self.cache_service.get_hot_products(1)

        # Create more events
        PixelEvent.objects.create(
            session=session,
            event_type="product_view",
            product_id="prod_1",
            product_title="Laptop",
        )

        # Second call - cache hit (should still show 1 view)
        result2 = self.cache_service.get_hot_products(1)

        self.assertEqual(result1[0]["views"], 1)
        self.assertEqual(result2[0]["views"], 1)  # From cache

    def test_get_cart_abandonment_cache_miss(self):
        """Test cart abandonment with cache miss."""
        # Create session with cart but no checkout
        session1 = CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_1",
            total_cart_value=Decimal("50.00"),
        )

        # Create session with completed checkout
        session2 = CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_2",
            total_cart_value=Decimal("100.00"),
        )

        PixelEvent.objects.create(
            session=session2,
            event_type="checkout_completed",
        )

        result = self.cache_service.get_cart_abandonment(24)

        self.assertEqual(result["total_carts"], 2)
        self.assertEqual(result["completed"], 1)
        self.assertEqual(result["abandoned"], 1)
        self.assertEqual(result["abandonment_rate"], 0.5)  # 1/2
        self.assertEqual(result["total_abandoned_value"], 50.00)

    def test_get_cart_abandonment_cache_hit(self):
        """Test cart abandonment with cache hit."""
        # Create abandoned cart
        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_1",
            total_cart_value=Decimal("50.00"),
        )

        # First call - cache miss
        result1 = self.cache_service.get_cart_abandonment(24)

        # Create another abandoned cart
        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_2",
            total_cart_value=Decimal("75.00"),
        )

        # Second call - cache hit (shouldn't see new cart)
        result2 = self.cache_service.get_cart_abandonment(24)

        self.assertEqual(result1["abandoned"], 1)
        self.assertEqual(result2["abandoned"], 1)  # From cache

    def test_get_product_bundle_data_cache_miss(self):
        """Test product bundle data with cache miss."""
        ProductInteraction.objects.create(
            shop=self.shop,
            product_id="prod_123",
            product_title="Laptop",
            frequently_bought_together=[
                {"product_id": "prod_456", "title": "Mouse"},
            ],
            overall_conversion_rate=0.05,
        )

        result = self.cache_service.get_product_bundle_data("prod_123")

        self.assertIsNotNone(result)
        self.assertEqual(result["product_id"], "prod_123")
        self.assertEqual(result["conversion_rate"], 0.05)
        self.assertEqual(len(result["frequently_bought_together"]), 1)

    def test_get_product_bundle_data_not_found(self):
        """Test product bundle data for non-existent product."""
        result = self.cache_service.get_product_bundle_data("nonexistent")

        self.assertIsNone(result)

    def test_increment_session_counter(self):
        """Test incrementing session counter."""
        count1 = self.cache_service.increment_session_counter()
        count2 = self.cache_service.increment_session_counter()
        count3 = self.cache_service.increment_session_counter()

        self.assertEqual(count1, 1)
        self.assertEqual(count2, 2)
        self.assertEqual(count3, 3)

    def test_decrement_session_counter(self):
        """Test decrementing session counter."""
        self.cache_service.increment_session_counter()
        self.cache_service.increment_session_counter()
        self.cache_service.increment_session_counter()

        count1 = self.cache_service.decrement_session_counter()
        count2 = self.cache_service.decrement_session_counter()

        self.assertEqual(count1, 2)
        self.assertEqual(count2, 1)

    def test_decrement_session_counter_doesnt_go_negative(self):
        """Test session counter doesn't go below zero."""
        count = self.cache_service.decrement_session_counter()

        self.assertEqual(count, 0)

    def test_get_session_count(self):
        """Test getting current session count."""
        self.cache_service.increment_session_counter()
        self.cache_service.increment_session_counter()

        count = self.cache_service.get_session_count()

        self.assertEqual(count, 2)

    def test_increment_event_counter(self):
        """Test incrementing event counter by type."""
        count1 = self.cache_service.increment_event_counter("product_view")
        count2 = self.cache_service.increment_event_counter("product_view")
        count3 = self.cache_service.increment_event_counter("add_to_cart")

        self.assertEqual(count1, 1)
        self.assertEqual(count2, 2)
        self.assertEqual(count3, 1)  # Different event type

    def test_invalidate_cache(self):
        """Test cache invalidation."""
        # Populate cache
        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_1",
            is_active=True,
        )

        result1 = self.cache_service.get_active_sessions(30)
        self.assertEqual(result1["count"], 1)

        # Invalidate cache
        self.cache_service.invalidate_cache()

        # Add new session
        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_2",
            is_active=True,
        )

        # Should now see both sessions (cache was cleared)
        result2 = self.cache_service.get_active_sessions(30)
        self.assertEqual(result2["count"], 2)

    def test_get_cache_stats(self):
        """Test getting cache stats."""
        stats = self.cache_service.get_cache_stats()

        self.assertIn("cache_backend", stats)
        self.assertIn("active", stats)


class RealTimeAggregatorTest(TestCase):
    """Test RealTimeAggregator functionality."""

    def setUp(self):
        """Create test shop."""
        cache.clear()

        self.shop = Shop.objects.create(
            shopify_domain="test-pixel.myshopify.com",
            access_token="test_token",
            is_active=True,
        )

        self.aggregator = RealTimeAggregator(self.shop)

    def tearDown(self):
        """Clear cache after each test."""
        cache.clear()

    def test_aggregate_metrics(self):
        """Test aggregating all real-time metrics."""
        # Create test data
        session = CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_1",
            is_active=True,
            total_cart_value=Decimal("50.00"),
        )

        PixelEvent.objects.create(
            session=session,
            event_type="product_view",
            product_id="prod_1",
            product_title="Laptop",
        )

        metrics = self.aggregator.aggregate_metrics()

        self.assertIn("timestamp", metrics)
        self.assertIn("active_sessions", metrics)
        self.assertIn("hot_products", metrics)
        self.assertIn("cart_abandonment", metrics)
        self.assertIn("session_count", metrics)

    def test_should_broadcast_significant_events(self):
        """Test that significant events trigger broadcast."""
        self.assertTrue(self.aggregator.should_broadcast("add_to_cart"))
        self.assertTrue(self.aggregator.should_broadcast("checkout_started"))
        self.assertTrue(self.aggregator.should_broadcast("checkout_completed"))

    def test_should_not_broadcast_minor_events(self):
        """Test that minor events don't trigger broadcast."""
        self.assertFalse(self.aggregator.should_broadcast("page_view"))
        self.assertFalse(self.aggregator.should_broadcast("product_view"))
        self.assertFalse(self.aggregator.should_broadcast("search"))
