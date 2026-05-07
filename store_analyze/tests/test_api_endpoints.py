"""
Integration Tests for Store Analytics API Endpoints
"""

from django.test import TestCase, Client
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal

from store.models import Shop, CustomerProfile, CustomerPurchaseHistory, ProductSnapshot
from customer_analyze.models import CustomerSession


class StoreAnalyticsAPITestCase(TestCase):
    """Integration tests for store analytics endpoints."""

    def setUp(self):
        """Set up test data."""
        self.client = Client()

        # Create test shop
        self.shop = Shop.objects.create(
            shopify_domain="store-api-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        # Create customer
        self.customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="store-customer-123",
            email="customer@example.com",
            total_orders=10,
            total_spent=Decimal("5000.00"),
        )

        # Create products
        self.product = ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="store-prod-001",
            title="Test Product",
            status="active",
            price=Decimal("500.00"),
            product_type="Electronics",
            views_count=1000,
            add_to_cart_count=100,
            purchase_count=50,
            revenue=Decimal("25000.00"),
        )

        # Create orders over the past 90 days
        for i in range(30):
            CustomerPurchaseHistory.objects.create(
                customer=self.customer,
                shopify_order_id=f"store-order-{i}",
                order_number=f"#ST{i}",
                order_date=timezone.now() - timedelta(days=i * 3),
                order_total=Decimal("500.00"),
                fulfillment_status="fulfilled",
                is_cancelled=False,
                is_refunded=False,
            )

        # Create sessions
        for i in range(50):
            abandoned = i % 3 == 0  # Every 3rd session is abandoned
            CustomerSession.objects.create(
                shop=self.shop,
                session_id=f"store-session-{i}",
                customer_id=self.customer.shopify_customer_id if i % 2 == 0 else None,
                started_at=timezone.now() - timedelta(days=i),
                last_activity=timezone.now() - timedelta(days=i),
                page_views=5,
                abandoned_cart=abandoned,
                total_cart_value=Decimal("500.00") if abandoned else Decimal("0.00"),
                is_active=False,
            )

        self.auth_header = {
            "HTTP_X_SHOPIFY_SHOP_DOMAIN": "store-api-test.myshopify.com"
        }

    def test_dashboard_overview_endpoint(self):
        """Test /api/analytics/store/dashboard/overview/ endpoint."""
        response = self.client.get(
            "/api/analytics/store/dashboard/overview/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("period", data)
        self.assertIn("sales", data)
        self.assertIn("sessions", data)
        self.assertIn("customers", data)
        self.assertIn("top_products", data)

        # Check sales metrics
        sales = data["sales"]
        self.assertIn("total_orders", sales)
        self.assertIn("total_revenue", sales)
        self.assertIn("average_order_value", sales)
        self.assertIn("conversion_rate", sales)
        self.assertIn("cart_abandonment_rate", sales)

        # Validate data types
        self.assertIsInstance(sales["total_orders"], int)
        self.assertIsInstance(sales["total_revenue"], (int, float))
        self.assertGreaterEqual(sales["conversion_rate"], 0)
        self.assertLessEqual(sales["conversion_rate"], 100)

    def test_sales_trends_endpoint(self):
        """Test /api/analytics/store/sales/trends/ endpoint."""
        response = self.client.get(
            "/api/analytics/store/sales/trends/?period=7d", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("summary", data)
        self.assertIn("time_series", data)

        summary = data["summary"]
        self.assertIn("total_orders", summary)
        self.assertIn("total_revenue", summary)
        self.assertIn("average_order_value", summary)

        # Check time series
        time_series = data["time_series"]
        self.assertIsInstance(time_series, list)

        # Each point should have date, orders, revenue
        if len(time_series) > 0:
            point = time_series[0]
            self.assertIn("date", point)
            self.assertIn("orders", point)
            self.assertIn("revenue", point)

    def test_sales_trends_30d_period(self):
        """Test 30-day period for sales trends."""
        response = self.client.get(
            "/api/analytics/store/sales/trends/?period=30d", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Should have more data points than 7d period
        self.assertGreater(len(data["time_series"]), 0)

    def test_sales_trends_90d_period(self):
        """Test 90-day period for sales trends."""
        response = self.client.get(
            "/api/analytics/store/sales/trends/?period=90d", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Should cover full date range
        self.assertIsInstance(data["time_series"], list)

    def test_abandoned_carts_endpoint(self):
        """Test /api/analytics/store/sales/abandoned-carts/ endpoint."""
        response = self.client.get(
            "/api/analytics/store/sales/abandoned-carts/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("summary", data)
        self.assertIn("top_abandoned_products", data)

        summary = data["summary"]
        self.assertIn("total_abandoned_carts", summary)
        self.assertIn("abandoned_cart_value", summary)
        self.assertIn("abandonment_rate", summary)

        # Should have abandoned carts from test data
        self.assertGreater(summary["total_abandoned_carts"], 0)

    def test_sales_funnel_endpoint(self):
        """Test /api/analytics/store/sales/funnel/ endpoint."""
        response = self.client.get(
            "/api/analytics/store/sales/funnel/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure - API returns funnel_stages
        self.assertIn("funnel_stages", data)
        funnel = data["funnel_stages"]

        # Should have funnel stages
        self.assertIsInstance(funnel, list)

        # Check each stage has required fields
        for stage in funnel:
            self.assertIn("stage", stage)
            self.assertIn("count", stage)
            # API returns percentage instead of conversion_rate
            self.assertIn("percentage", stage)

    def test_channel_attribution_endpoint(self):
        """Test /api/analytics/store/sales/channels/ endpoint."""
        response = self.client.get(
            "/api/analytics/store/sales/channels/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("summary", data)
        self.assertIn("channels", data)

    def test_authentication_required(self):
        """Test that store endpoints require authentication."""
        response = self.client.get("/api/analytics/store/dashboard/overview/")

        self.assertEqual(response.status_code, 403)

    def test_invalid_period_parameter(self):
        """Test handling of invalid period parameter."""
        response = self.client.get(
            "/api/analytics/store/sales/trends/?period=invalid", **self.auth_header
        )

        # Should either use default or return error
        self.assertIn(response.status_code, [200, 400])


class DashboardMetricsTestCase(TestCase):
    """Test dashboard metrics calculations."""

    def setUp(self):
        """Set up test data."""
        self.client = Client()

        self.shop = Shop.objects.create(
            shopify_domain="dashboard-metrics-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        self.customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="dashboard-customer",
            email="dashboard@example.com",
            total_orders=5,
            total_spent=Decimal("2500.00"),
            customer_segment="loyal",
        )

        # Create exactly 10 orders with known totals
        for i in range(10):
            CustomerPurchaseHistory.objects.create(
                customer=self.customer,
                shopify_order_id=f"dashboard-order-{i}",
                order_number=f"#DM{i}",
                order_date=timezone.now() - timedelta(days=i),
                order_total=Decimal("100.00"),
                fulfillment_status="fulfilled",
                is_cancelled=False,
                is_refunded=False,
            )

        # Create 20 sessions
        for i in range(20):
            CustomerSession.objects.create(
                shop=self.shop,
                session_id=f"dashboard-session-{i}",
                started_at=timezone.now() - timedelta(days=i),
                last_activity=timezone.now() - timedelta(days=i),
                page_views=5,
                abandoned_cart=i >= 10,  # Half abandoned
                is_active=False,
            )

        self.auth_header = {
            "HTTP_X_SHOPIFY_SHOP_DOMAIN": "dashboard-metrics-test.myshopify.com"
        }

    def test_conversion_rate_calculation(self):
        """Test conversion rate is calculated correctly."""
        response = self.client.get(
            "/api/analytics/store/dashboard/overview/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        sales = data["sales"]
        # 10 orders / 20 sessions = 50% conversion
        expected_conversion = 50.0
        self.assertAlmostEqual(sales["conversion_rate"], expected_conversion, delta=1.0)

    def test_cart_abandonment_calculation(self):
        """Test cart abandonment rate calculation."""
        response = self.client.get(
            "/api/analytics/store/dashboard/overview/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        sales = data["sales"]
        # 10 abandoned / 20 sessions = 50% abandonment
        expected_abandonment = 50.0
        self.assertAlmostEqual(
            sales["cart_abandonment_rate"], expected_abandonment, delta=1.0
        )

    def test_average_order_value_calculation(self):
        """Test AOV calculation."""
        response = self.client.get(
            "/api/analytics/store/dashboard/overview/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        sales = data["sales"]
        # All orders are $100, so AOV should be $100
        expected_aov = 100.0
        self.assertAlmostEqual(sales["average_order_value"], expected_aov, delta=0.01)


class SalesTrendsTestCase(TestCase):
    """Test sales trends functionality."""

    def setUp(self):
        """Set up test data."""
        self.client = Client()

        self.shop = Shop.objects.create(
            shopify_domain="trends-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        self.customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="trends-customer",
            email="trends@example.com",
        )

        # Create orders with specific pattern
        # 1 order per day for last 7 days, $200 each
        for i in range(7):
            CustomerPurchaseHistory.objects.create(
                customer=self.customer,
                shopify_order_id=f"trend-order-{i}",
                order_number=f"#TR{i}",
                order_date=timezone.now() - timedelta(days=i),
                order_total=Decimal("200.00"),
                fulfillment_status="fulfilled",
            )

        self.auth_header = {"HTTP_X_SHOPIFY_SHOP_DOMAIN": "trends-test.myshopify.com"}

    def test_daily_breakdown(self):
        """Test that daily breakdown is accurate."""
        response = self.client.get(
            "/api/analytics/store/sales/trends/?period=7d", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Should have 7 days of data
        time_series = data["time_series"]

        # Each day should have the expected order
        total_orders = sum(point["orders"] for point in time_series)
        total_revenue = sum(point["revenue"] for point in time_series)

        self.assertEqual(total_orders, 7)
        self.assertAlmostEqual(float(total_revenue), 1400.0, delta=0.01)


class AbandonedCartAnalysisTestCase(TestCase):
    """Test abandoned cart analysis."""

    def setUp(self):
        """Set up test data."""
        self.client = Client()

        self.shop = Shop.objects.create(
            shopify_domain="abandoned-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        # Create product
        self.product = ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="abandoned-prod-001",
            title="Abandoned Product",
            status="active",
            price=Decimal("299.99"),
            product_type="Test",
        )

        # Create abandoned cart sessions
        for i in range(15):
            CustomerSession.objects.create(
                shop=self.shop,
                session_id=f"abandoned-session-{i}",
                started_at=timezone.now() - timedelta(days=i),
                last_activity=timezone.now() - timedelta(days=i),
                page_views=8,
                products_viewed=["abandoned-prod-001", "abandoned-prod-002"],
                cart_items=[{"product_id": "abandoned-prod-001", "quantity": 1}],
                total_cart_value=Decimal("299.99"),
                abandoned_cart=True,
                is_active=False,
            )

        self.auth_header = {
            "HTTP_X_SHOPIFY_SHOP_DOMAIN": "abandoned-test.myshopify.com"
        }

    def test_abandoned_cart_value_calculation(self):
        """Test total abandoned cart value."""
        response = self.client.get(
            "/api/analytics/store/sales/abandoned-carts/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        summary = data["summary"]
        # 15 carts * $299.99 = $4,499.85
        expected_value = 15 * 299.99
        self.assertAlmostEqual(
            float(summary["abandoned_cart_value"]), expected_value, delta=1.0
        )

    def test_abandoned_products_identified(self):
        """Test that abandoned products are identified."""
        response = self.client.get(
            "/api/analytics/store/sales/abandoned-carts/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Should have list of abandoned products
        self.assertIn("top_abandoned_products", data)
        products = data["top_abandoned_products"]
        self.assertGreater(len(products), 0)


class EmptyDataHandlingTestCase(TestCase):
    """Test handling of shops with no data."""

    def setUp(self):
        """Set up empty shop."""
        self.client = Client()

        self.shop = Shop.objects.create(
            shopify_domain="empty-store-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="free",
            is_active=True,
        )

        self.auth_header = {
            "HTTP_X_SHOPIFY_SHOP_DOMAIN": "empty-store-test.myshopify.com"
        }

    def test_dashboard_with_no_data(self):
        """Test dashboard endpoint with no data."""
        response = self.client.get(
            "/api/analytics/store/dashboard/overview/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Should return zeros, not errors
        self.assertEqual(data["sales"]["total_orders"], 0)
        self.assertEqual(data["sales"]["total_revenue"], 0)

    def test_sales_trends_with_no_data(self):
        """Test sales trends with no orders."""
        response = self.client.get(
            "/api/analytics/store/sales/trends/?period=7d", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["summary"]["total_orders"], 0)

    def test_abandoned_carts_with_no_data(self):
        """Test abandoned carts with no sessions."""
        response = self.client.get(
            "/api/analytics/store/sales/abandoned-carts/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["summary"]["total_abandoned_carts"], 0)


# ── Intent card surface tests ─────────────────────────────────────────────────

from unittest.mock import patch  # noqa: E402
from django.test import override_settings  # noqa: E402
from store_analyze.services.intent_service import StoreIntentService  # noqa: E402


@override_settings(SECURE_SSL_REDIRECT=False)
class DashboardIntentCardsTestCase(TestCase):
    """Tests that verify intent_cards are surfaced in the dashboard overview response."""

    DASHBOARD_URL = "/api/analytics/store/dashboard/overview/"

    def setUp(self):
        self.client = Client()
        self.shop = Shop.objects.create(
            shopify_domain="intent-dashboard.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )
        self.customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="intent-customer-1",
            email="intent@example.com",
        )
        self.auth_header = {
            "HTTP_X_SHOPIFY_SHOP_DOMAIN": "intent-dashboard.myshopify.com",
            # Access token must match what get_access_token() decrypts to.
            # The shop model encrypts on save and decrypts on get_access_token(),
            # so the plaintext value used at creation is the correct comparison target.
            "HTTP_X_SHOPIFY_ACCESS_TOKEN": "test_token_encrypted",
        }

    def _make_order(self, order_id, days_ago, total="100.00", products=None):
        return CustomerPurchaseHistory.objects.create(
            customer=self.customer,
            shopify_order_id=order_id,
            order_number=f"#{order_id}",
            order_date=timezone.now() - timedelta(days=days_ago),
            order_total=Decimal(total),
            is_cancelled=False,
            is_refunded=False,
            products_purchased=products or [],
        )

    # ── 1. Response includes intent_cards field ───────────────────────────────

    def test_dashboard_response_includes_intent_cards(self):
        response = self.client.get(self.DASHBOARD_URL, **self.auth_header)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("intent_cards", data)
        self.assertIsInstance(data["intent_cards"], list)

    def test_existing_dashboard_fields_preserved(self):
        response = self.client.get(self.DASHBOARD_URL, **self.auth_header)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        for field in ("last_synced", "period", "sales", "lifetime", "top_products"):
            self.assertIn(field, data)

    # ── 2. Empty shop returns intent_cards = [] ───────────────────────────────

    def test_empty_shop_returns_empty_intent_cards(self):
        # No orders created — service should return []
        response = self.client.get(self.DASHBOARD_URL, **self.auth_header)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["intent_cards"], [])

    # ── 3. Real card appears when threshold met ───────────────────────────────

    def test_intent_cards_appear_when_threshold_met(self):
        # Low-stock card: an active product with inventory < 10 that was sold
        ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="prod-low-1",
            title="Low Stock Item",
            handle="low-stock-item",
            status="active",
            inventory_quantity=3,
            price=Decimal("20.00"),
        )
        for i in range(3):
            self._make_order(
                f"IC-ORDER-{i}",
                days_ago=i + 1,
                total="20.00",
                products=[{"id": "prod-low-1", "title": "Low Stock Item",
                            "price": "20.00", "quantity": 1}],
            )

        response = self.client.get(self.DASHBOARD_URL, **self.auth_header)
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertIsInstance(data["intent_cards"], list)
        self.assertGreaterEqual(len(data["intent_cards"]), 1)

        # Verify card schema
        card = data["intent_cards"][0]
        for key in ("id", "type", "severity", "title", "summary", "evidence",
                    "action", "confidence"):
            self.assertIn(key, card)

    # ── 4. Existing dashboard metrics are unchanged ───────────────────────────

    def test_existing_metrics_unchanged(self):
        for i in range(3):
            self._make_order(f"METRIC-ORDER-{i}", days_ago=i + 1, total="50.00")

        response = self.client.get(self.DASHBOARD_URL, **self.auth_header)
        self.assertEqual(response.status_code, 200)
        data = response.json()

        sales = data["sales"]
        self.assertIn("total_orders", sales)
        self.assertIn("total_revenue", sales)
        self.assertIn("average_order_value", sales)
        self.assertIn("total_units", sales)
        self.assertEqual(sales["total_orders"], 3)
        self.assertAlmostEqual(sales["total_revenue"], 150.0, delta=0.01)
        self.assertAlmostEqual(sales["average_order_value"], 50.0, delta=0.01)

    # ── 5. Intent service failure does not break dashboard ────────────────────

    def test_intent_service_failure_does_not_break_dashboard(self):
        self._make_order("CRASH-ORDER-1", days_ago=2, total="100.00")

        with patch.object(
            StoreIntentService, "get_intent_cards", side_effect=RuntimeError("boom")
        ):
            response = self.client.get(self.DASHBOARD_URL, **self.auth_header)

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["intent_cards"], [])
        # Existing fields still present
        for field in ("last_synced", "period", "sales", "lifetime", "top_products"):
            self.assertIn(field, data)

    # ── 6. Correct date window is passed to intent service ────────────────────

    def test_correct_date_window_passed_to_intent_service(self):
        captured = {}

        def mock_get_intent_cards(shop, start_date=None, end_date=None, limit=5):
            captured["shop"] = shop
            captured["start_date"] = start_date
            captured["end_date"] = end_date
            captured["limit"] = limit
            return []

        with patch.object(
            StoreIntentService, "get_intent_cards", side_effect=mock_get_intent_cards
        ):
            response = self.client.get(self.DASHBOARD_URL, **self.auth_header)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(captured["shop"], self.shop)
        self.assertIsNotNone(captured["start_date"])
        self.assertIsNotNone(captured["end_date"])
        self.assertLess(captured["start_date"], captured["end_date"])
        self.assertEqual(captured["limit"], 5)

    # ── 7. days=90 parameter is honored ──────────────────────────────────────

    def test_days_90_param_passed_to_intent_service(self):
        captured = {}

        def mock_get_intent_cards(shop, start_date=None, end_date=None, limit=5):
            captured["start_date"] = start_date
            captured["end_date"] = end_date
            return []

        with patch.object(
            StoreIntentService, "get_intent_cards", side_effect=mock_get_intent_cards
        ):
            response = self.client.get(
                self.DASHBOARD_URL + "?days=90", **self.auth_header
            )

        self.assertEqual(response.status_code, 200)
        delta = captured["end_date"] - captured["start_date"]
        # 90-day window → 89 days timedelta
        self.assertGreaterEqual(delta.days, 88)
        self.assertLessEqual(delta.days, 90)

    # ── 8. days=7 parameter is honored ───────────────────────────────────────

    def test_days_7_param_passed_to_intent_service(self):
        captured = {}

        def mock_get_intent_cards(shop, start_date=None, end_date=None, limit=5):
            captured["start_date"] = start_date
            captured["end_date"] = end_date
            return []

        with patch.object(
            StoreIntentService, "get_intent_cards", side_effect=mock_get_intent_cards
        ):
            response = self.client.get(
                self.DASHBOARD_URL + "?days=7", **self.auth_header
            )

        self.assertEqual(response.status_code, 200)
        delta = captured["end_date"] - captured["start_date"]
        # 7-day window → 6 days timedelta
        self.assertGreaterEqual(delta.days, 5)
        self.assertLessEqual(delta.days, 7)

    # ── 9. Invalid days falls back to 30 ─────────────────────────────────────

    def test_invalid_days_falls_back_to_30(self):
        captured = {}

        def mock_get_intent_cards(shop, start_date=None, end_date=None, limit=5):
            captured["start_date"] = start_date
            captured["end_date"] = end_date
            return []

        with patch.object(
            StoreIntentService, "get_intent_cards", side_effect=mock_get_intent_cards
        ):
            response = self.client.get(
                self.DASHBOARD_URL + "?days=999", **self.auth_header
            )

        self.assertEqual(response.status_code, 200)
        delta = captured["end_date"] - captured["start_date"]
        # 30-day window → 29 days timedelta
        self.assertGreaterEqual(delta.days, 28)
        self.assertLessEqual(delta.days, 30)
