"""
Tests for pixel tracking service.
"""

from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from datetime import timedelta
from unittest.mock import patch, MagicMock

from store.models import Shop, CustomerProfile, CustomerPurchaseHistory
from customer_analyze.models import (
    CustomerSession,
    PixelEvent,
    ProductInteraction,
    RealTimeBundleRecommendation,
)
from customer_analyze.services.pixel_tracking_service import PixelTrackingService


class PixelTrackingServiceTest(TestCase):
    """Test PixelTrackingService functionality."""

    def setUp(self):
        """Create test shop."""
        self.shop = Shop.objects.create(
            shopify_domain="test-pixel.myshopify.com",
            access_token="test_token",
            is_active=True,
        )

        self.service = PixelTrackingService(self.shop)

    def test_track_page_view_event(self):
        """Test tracking a page view event."""
        event_data = {
            "session_id": "session_123",
            "event_type": "page_view",
            "url": "/products/cool-product",
            "device_type": "desktop",
            "user_agent": "Mozilla/5.0...",
        }

        event = self.service.track_event(event_data)

        self.assertEqual(event.event_type, "page_view")
        self.assertEqual(event.session.session_id, "session_123")
        self.assertEqual(event.session.shop, self.shop)

        # Session should be created
        session = CustomerSession.objects.get(session_id="session_123")
        self.assertTrue(session.is_active)
        self.assertEqual(session.page_views, 1)

    def test_track_product_view_event(self):
        """Test tracking a product view event."""
        event_data = {
            "session_id": "session_123",
            "event_type": "product_view",
            "product_id": "prod_123",
            "product_title": "Cool Product",
            "product_price": 29.99,
            "variant_id": "var_456",
        }

        event = self.service.track_event(event_data)

        self.assertEqual(event.event_type, "product_view")
        self.assertEqual(event.product_id, "prod_123")
        self.assertEqual(event.product_title, "Cool Product")

        # Session should track product view
        session = CustomerSession.objects.get(session_id="session_123")
        self.assertIn("prod_123", session.products_viewed)

        # Product interaction should be created and updated
        interaction = ProductInteraction.objects.get(
            shop=self.shop, product_id="prod_123"
        )
        # View count is incremented and metrics are updated
        self.assertGreaterEqual(interaction.view_count, 1)

    def test_track_add_to_cart_event(self):
        """Test tracking add to cart event."""
        # Create session first
        self.service.track_event(
            {"session_id": "session_123", "event_type": "page_view"}
        )

        event_data = {
            "session_id": "session_123",
            "event_type": "add_to_cart",
            "product_id": "prod_123",
            "product_title": "Cool Product",
            "product_price": 29.99,
            "cart_items": [{"id": "prod_123", "quantity": 1, "price": 29.99}],
            "cart_total": 29.99,
            "cart_item_count": 1,
        }

        event = self.service.track_event(event_data)

        self.assertEqual(event.event_type, "add_to_cart")
        # Compare as float since model may store as float
        self.assertEqual(float(event.cart_total), 29.99)

        # Session should update cart
        session = CustomerSession.objects.get(session_id="session_123")
        self.assertEqual(len(session.cart_items), 1)
        self.assertEqual(session.total_cart_value, Decimal("29.99"))

        # Product interaction should be updated
        interaction = ProductInteraction.objects.get(
            shop=self.shop, product_id="prod_123"
        )
        self.assertGreaterEqual(interaction.add_to_cart_count, 1)

    def test_track_search_event(self):
        """Test tracking search event."""
        event_data = {
            "session_id": "session_123",
            "event_type": "search",
            "search_query": "laptop backpack",
        }

        event = self.service.track_event(event_data)

        self.assertEqual(event.event_type, "search")
        self.assertEqual(event.search_query, "laptop backpack")

        # Session should track search
        session = CustomerSession.objects.get(session_id="session_123")
        self.assertIn("laptop backpack", session.search_queries)

    def test_track_collection_view_event(self):
        """Test tracking collection view event."""
        event_data = {
            "session_id": "session_123",
            "event_type": "collection_view",
            "collection_id": "col_123",
            "collection_title": "Electronics",
        }

        event = self.service.track_event(event_data)

        self.assertEqual(event.event_type, "collection_view")
        self.assertEqual(event.collection_id, "col_123")

        # Session should track collection
        session = CustomerSession.objects.get(session_id="session_123")
        self.assertIn("col_123", session.collections_browsed)

    def test_track_checkout_started_event(self):
        """Test tracking checkout started event."""
        event_data = {
            "session_id": "session_123",
            "event_type": "checkout_started",
            "checkout_token": "checkout_abc123",
            "cart_total": 99.99,
            "cart_item_count": 3,
        }

        event = self.service.track_event(event_data)

        self.assertEqual(event.event_type, "checkout_started")
        self.assertEqual(event.checkout_token, "checkout_abc123")

    def test_track_checkout_completed_event(self):
        """Test tracking checkout completed event."""
        event_data = {
            "session_id": "session_123",
            "event_type": "checkout_completed",
            "order_id": "order_123",
            "cart_total": 99.99,
            "cart_item_count": 3,
        }

        event = self.service.track_event(event_data)

        self.assertEqual(event.event_type, "checkout_completed")
        self.assertEqual(event.order_id, "order_123")

    def test_session_reuses_existing_active_session(self):
        """Test that events reuse existing active session."""
        # Create first event
        self.service.track_event(
            {"session_id": "session_123", "event_type": "page_view"}
        )

        # Create second event with same session
        self.service.track_event(
            {
                "session_id": "session_123",
                "event_type": "product_view",
                "product_id": "prod_123",
            }
        )

        # Should only have one session
        sessions = CustomerSession.objects.filter(session_id="session_123")
        self.assertEqual(sessions.count(), 1)

        # Session should have 2 page views (one implicit from product view)
        session = sessions.first()
        self.assertEqual(session.events.count(), 2)

    def test_session_timeout_creates_new_session(self):
        """Test that old sessions are marked inactive."""
        # Create session
        self.service.track_event(
            {"session_id": "session_123", "event_type": "page_view"}
        )

        # Manually set last_activity to old time (31 minutes ago - past 30 min timeout)
        session = CustomerSession.objects.get(session_id="session_123", is_active=True)
        old_session_id = session.id
        old_time = timezone.now() - timedelta(minutes=31)

        # Use update() instead of save() to avoid auto_now field issues
        CustomerSession.objects.filter(id=session.id).update(last_activity=old_time)

        # Verify it's been saved with old time
        session.refresh_from_db()
        self.assertTrue(session.is_active)  # Still active before new event
        self.assertEqual(
            session.last_activity, old_time, "Last activity should be set to old time"
        )

        # Track new event with same session_id
        # This should trigger the timeout logic and mark old session inactive
        self.service.track_event(
            {"session_id": "session_123", "event_type": "page_view"}
        )

        # Old session should be marked inactive
        old_session = CustomerSession.objects.get(id=old_session_id)
        self.assertFalse(
            old_session.is_active, "Old session should be marked inactive after timeout"
        )

        # New active session should exist
        active_sessions = CustomerSession.objects.filter(
            session_id="session_123", is_active=True
        )
        self.assertEqual(
            active_sessions.count(), 1, "Should have exactly one active session"
        )
        new_session = active_sessions.first()
        self.assertNotEqual(
            new_session.id, old_session_id, "New session should have different ID"
        )

    def test_track_event_updates_customer_info(self):
        """Test that customer info is updated when available."""
        # Create anonymous session
        self.service.track_event(
            {"session_id": "session_123", "event_type": "page_view"}
        )

        session = CustomerSession.objects.get(session_id="session_123")
        self.assertIsNone(session.customer_id)

        # Track event with customer info
        self.service.track_event(
            {
                "session_id": "session_123",
                "event_type": "page_view",
                "customer_id": "cust_123",
                "customer_email": "test@example.com",
            }
        )

        session.refresh_from_db()
        self.assertEqual(session.customer_id, "cust_123")
        self.assertEqual(session.customer_email, "test@example.com")

    def test_generate_bundle_recommendation(self):
        """Test generating bundle recommendations."""
        # Create session
        session = CustomerSession.objects.create(
            shop=self.shop, session_id="session_123"
        )

        # Create product interaction with bundle data
        ProductInteraction.objects.create(
            shop=self.shop,
            product_id="prod_123",
            product_title="Laptop",
            purchase_count=20,
            frequently_bought_together=[
                {"product_id": "prod_456", "title": "Mouse", "count": 15, "price": 25},
                {
                    "product_id": "prod_789",
                    "title": "Keyboard",
                    "count": 10,
                    "price": 50,
                },
            ],
        )

        recommendation = self.service.generate_bundle_recommendation(
            "session_123", "prod_123"
        )

        self.assertIsNotNone(recommendation)
        self.assertEqual(recommendation.trigger_product_id, "prod_123")
        self.assertEqual(len(recommendation.recommended_products), 2)
        self.assertGreater(recommendation.confidence_score, 0)
        self.assertEqual(recommendation.algorithm_used, "frequently_bought_together")

    def test_generate_bundle_recommendation_no_data(self):
        """Test bundle recommendation with no interaction data."""
        # Create session
        CustomerSession.objects.create(shop=self.shop, session_id="session_123")

        recommendation = self.service.generate_bundle_recommendation(
            "session_123", "prod_nonexistent"
        )

        self.assertIsNone(recommendation)

    def test_generate_bundle_recommendation_fallback_to_viewed(self):
        """Test bundle recommendation falls back to viewed together."""
        # Create session
        CustomerSession.objects.create(shop=self.shop, session_id="session_123")

        # Create product with only viewed together data
        ProductInteraction.objects.create(
            shop=self.shop,
            product_id="prod_123",
            product_title="Laptop",
            purchase_count=5,
            frequently_bought_together=[],  # Empty
            frequently_viewed_together=[
                {"product_id": "prod_456", "title": "Monitor", "price": 200},
                {"product_id": "prod_789", "title": "Desk", "price": 150},
            ],
        )

        recommendation = self.service.generate_bundle_recommendation(
            "session_123", "prod_123"
        )

        self.assertIsNotNone(recommendation)
        self.assertEqual(len(recommendation.recommended_products), 2)

    def test_track_bundle_interaction_shown(self):
        """Test tracking bundle recommendation shown."""
        # Create recommendation
        session = CustomerSession.objects.create(
            shop=self.shop, session_id="session_123"
        )
        recommendation = RealTimeBundleRecommendation.objects.create(
            shop=self.shop,
            session=session,
            trigger_product_id="prod_123",
            trigger_product_title="Laptop",
            recommended_products=[],
            bundle_discount_percent=Decimal("10"),
            estimated_bundle_value=Decimal("100.00"),
            estimated_savings=Decimal("10.00"),
            confidence_score=0.85,
            algorithm_used="frequently_bought_together",
        )

        self.service.track_bundle_interaction(recommendation.id, "shown")

        recommendation.refresh_from_db()
        self.assertTrue(recommendation.was_shown)
        self.assertIsNotNone(recommendation.shown_at)

    def test_track_bundle_interaction_clicked(self):
        """Test tracking bundle recommendation clicked."""
        session = CustomerSession.objects.create(
            shop=self.shop, session_id="session_123"
        )
        recommendation = RealTimeBundleRecommendation.objects.create(
            shop=self.shop,
            session=session,
            trigger_product_id="prod_123",
            trigger_product_title="Laptop",
            recommended_products=[],
            bundle_discount_percent=Decimal("10"),
            estimated_bundle_value=Decimal("100.00"),
            estimated_savings=Decimal("10.00"),
            confidence_score=0.85,
            algorithm_used="frequently_bought_together",
        )

        self.service.track_bundle_interaction(recommendation.id, "clicked")

        recommendation.refresh_from_db()
        self.assertTrue(recommendation.was_clicked)

    def test_track_bundle_interaction_accepted(self):
        """Test tracking bundle recommendation accepted."""
        session = CustomerSession.objects.create(
            shop=self.shop, session_id="session_123"
        )
        recommendation = RealTimeBundleRecommendation.objects.create(
            shop=self.shop,
            session=session,
            trigger_product_id="prod_123",
            trigger_product_title="Laptop",
            recommended_products=[],
            bundle_discount_percent=Decimal("10"),
            estimated_bundle_value=Decimal("100.00"),
            estimated_savings=Decimal("10.00"),
            confidence_score=0.85,
            algorithm_used="frequently_bought_together",
        )

        self.service.track_bundle_interaction(recommendation.id, "accepted")

        recommendation.refresh_from_db()
        self.assertTrue(recommendation.was_accepted)
        self.assertIsNotNone(recommendation.accepted_at)

    def test_get_session_analytics(self):
        """Test getting detailed session analytics."""
        # Create session with activity
        session = CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_123",
            customer_email="test@example.com",
            page_views=5,
            products_viewed=["prod1", "prod2"],
            cart_items=[{"id": "prod1", "quantity": 1}],
            total_cart_value=Decimal("29.99"),
            search_queries=["laptop"],
            device_type="desktop",
            utm_source="google",
            customer_segment="high_intent",
            intent_score=85,
        )

        # Add events
        PixelEvent.objects.create(
            session=session,
            event_type="product_view",
            product_id="prod1",
            product_title="Cool Product",
        )

        analytics = self.service.get_session_analytics("session_123")

        self.assertEqual(analytics["session_id"], "session_123")
        self.assertEqual(analytics["customer_email"], "test@example.com")
        self.assertTrue(analytics["is_active"])
        self.assertEqual(analytics["page_views"], 5)
        self.assertEqual(analytics["products_viewed_count"], 2)
        self.assertEqual(analytics["cart_items_count"], 1)
        self.assertEqual(analytics["customer_segment"], "high_intent")
        self.assertEqual(analytics["intent_score"], 85)
        self.assertEqual(len(analytics["events"]), 1)

    def test_get_conversion_funnel(self):
        """Test getting conversion funnel metrics."""
        # Create session
        session = CustomerSession.objects.create(
            shop=self.shop, session_id="session_123"
        )

        # Create funnel events
        PixelEvent.objects.create(session=session, event_type="product_view")
        PixelEvent.objects.create(session=session, event_type="product_view")
        PixelEvent.objects.create(session=session, event_type="add_to_cart")
        PixelEvent.objects.create(session=session, event_type="checkout_started")
        PixelEvent.objects.create(
            session=session,
            event_type="checkout_completed",
            cart_total=Decimal("99.99"),
        )

        funnel = self.service.get_conversion_funnel(hours=24)

        self.assertEqual(funnel["funnel_stages"][0]["stage"], "Product Views")
        self.assertEqual(funnel["funnel_stages"][0]["count"], 1)  # Unique session

        self.assertEqual(funnel["funnel_stages"][1]["stage"], "Add to Cart")
        self.assertEqual(funnel["funnel_stages"][1]["count"], 1)

        self.assertEqual(funnel["funnel_stages"][2]["stage"], "Checkout Started")
        self.assertEqual(funnel["funnel_stages"][2]["count"], 1)

        self.assertEqual(funnel["funnel_stages"][3]["stage"], "Purchase Complete")
        self.assertEqual(funnel["funnel_stages"][3]["count"], 1)

        # 100% conversion since we have complete funnel
        self.assertEqual(funnel["overall_conversion_rate"], 100.0)
        self.assertEqual(funnel["total_revenue"], 99.99)

    def test_get_live_segment_distribution(self):
        """Test getting live customer segment distribution."""
        # Create active sessions with different segments
        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_1",
            is_active=True,
            customer_segment="high_intent",
        )

        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_2",
            is_active=True,
            customer_segment="high_intent",
        )

        CustomerSession.objects.create(
            shop=self.shop,
            session_id="session_3",
            is_active=True,
            customer_segment="window_shopper",
        )

        distribution = self.service.get_live_segment_distribution()

        self.assertEqual(distribution["total_active_customers"], 3)
        self.assertEqual(len(distribution["segments"]), 2)

        # High intent should have 2 customers
        high_intent = next(
            s for s in distribution["segments"] if s["segment"] == "high_intent"
        )
        self.assertEqual(high_intent["count"], 2)
        self.assertAlmostEqual(high_intent["percentage"], 66.67, places=1)

    @patch("customer_analyze.services.pixel_tracking_service.PixelCacheService")
    def test_get_active_sessions_uses_cache(self, mock_cache_service):
        """Test that get_active_sessions uses cache service."""
        mock_cache_instance = MagicMock()
        mock_cache_service.return_value = mock_cache_instance

        service = PixelTrackingService(self.shop)
        service.get_active_sessions(30)

        mock_cache_instance.get_active_sessions.assert_called_once_with(30)

    @patch("customer_analyze.services.pixel_tracking_service.PixelCacheService")
    def test_get_hot_products_uses_cache(self, mock_cache_service):
        """Test that get_hot_products uses cache service."""
        mock_cache_instance = MagicMock()
        mock_cache_service.return_value = mock_cache_instance

        service = PixelTrackingService(self.shop)
        service.get_hot_products(1)

        mock_cache_instance.get_hot_products.assert_called_once_with(1)

    @patch("customer_analyze.services.pixel_tracking_service.PixelCacheService")
    def test_analyze_cart_abandonment_uses_cache(self, mock_cache_service):
        """Test that analyze_cart_abandonment uses cache service."""
        mock_cache_instance = MagicMock()
        mock_cache_service.return_value = mock_cache_instance

        service = PixelTrackingService(self.shop)
        service.analyze_cart_abandonment(24)

        mock_cache_instance.get_cart_abandonment.assert_called_once_with(24)
