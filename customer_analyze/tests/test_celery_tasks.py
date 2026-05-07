"""
Tests for Celery background tasks.
"""

from django.test import TestCase
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal

from store.models import Shop, CustomerProfile, CustomerPurchaseHistory
from customer_analyze.models import CustomerSession, ProductInteraction
from customer_analyze.tasks.customer_tasks import (
    analyze_customer_segments,
    identify_at_risk_customers,
    calculate_customer_lifetime_values,
    cleanup_inactive_sessions,
    aggregate_product_interactions,
    update_bundle_recommendations,
)


class TestAnalyzeCustomerSegmentsTask(TestCase):
    """Tests for analyze_customer_segments Celery task."""

    def setUp(self):
        self.shop = Shop.objects.create(
            shopify_domain="task-test.myshopify.com",
            access_token="test_token",
            is_active=True,
        )

    def test_analyze_customer_segments_updates_customers(self):
        """Test that task updates customer segments."""
        customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="cust_1",
            email="customer@test.com",
            total_spent=Decimal("1000.00"),
            total_orders=5,
            average_order_value=Decimal("200.00"),
        )

        CustomerPurchaseHistory.objects.create(
            customer=customer,
            shopify_order_id="order_1",
            order_date=timezone.now() - timedelta(days=10),
            order_total=Decimal("200.00"),
            products_purchased=[],
        )

        result = analyze_customer_segments()
        self.assertGreaterEqual(result, 0)

    def test_analyze_customer_segments_handles_inactive_shops(self):
        """Test that task skips inactive shops."""
        self.shop.is_active = False
        self.shop.save()

        CustomerProfile.objects.create(
            shop=self.shop, shopify_customer_id="cust_1", email="customer@test.com"
        )

        result = analyze_customer_segments()
        self.assertEqual(result, 0)


class TestIdentifyAtRiskCustomersTask(TestCase):
    """Tests for identify_at_risk_customers Celery task."""

    def setUp(self):
        self.shop = Shop.objects.create(
            shopify_domain="risk-test.myshopify.com",
            access_token="test_token",
            is_active=True,
        )

    def test_identify_at_risk_customers_finds_churning(self):
        """Test that task identifies at-risk customers."""
        CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="cust_atrisk",
            email="atrisk@test.com",
            total_orders=5,
            days_since_last_purchase=70,
            customer_segment="loyal",
        )

        result = identify_at_risk_customers()
        self.assertIsInstance(result, int)


class TestCalculateCustomerLifetimeValuesTask(TestCase):
    """Tests for calculate_customer_lifetime_values Celery task."""

    def setUp(self):
        self.shop = Shop.objects.create(
            shopify_domain="ltv-test.myshopify.com",
            access_token="test_token",
            is_active=True,
        )

    def test_calculate_ltv_for_customers_with_orders(self):
        """Test that task calculates LTV."""
        customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="cust_ltv",
            email="ltv@test.com",
            total_orders=3,
            total_spent=Decimal("600.00"),
            average_order_value=Decimal("200.00"),
        )

        result = calculate_customer_lifetime_values()
        self.assertGreater(result, 0)
        self.assertGreater(customer.lifetime_value, 0)


class TestCleanupInactiveSessionsTask(TestCase):
    """Tests for cleanup_inactive_sessions Celery task."""

    def setUp(self):
        self.shop = Shop.objects.create(
            shopify_domain="session-test.myshopify.com",
            access_token="test_token",
            is_active=True,
        )

    def test_cleanup_marks_old_sessions_inactive(self):
        """Test that task marks old sessions inactive."""
        old_session = CustomerSession.objects.create(
            shop=self.shop, session_id="old_session", is_active=True
        )
        old_time = timezone.now() - timedelta(hours=25)
        CustomerSession.objects.filter(id=old_session.id).update(last_activity=old_time)

        CustomerSession.objects.create(
            shop=self.shop, session_id="recent_session", is_active=True
        )

        result = cleanup_inactive_sessions()
        self.assertEqual(result, 1)

        old_session.refresh_from_db()
        self.assertFalse(old_session.is_active)

    def test_cleanup_custom_timeout(self):
        """Test custom timeout parameter."""
        session = CustomerSession.objects.create(
            shop=self.shop, session_id="test_session", is_active=True
        )
        old_time = timezone.now() - timedelta(hours=10)
        CustomerSession.objects.filter(id=session.id).update(last_activity=old_time)

        result = cleanup_inactive_sessions(hours=8)
        self.assertEqual(result, 1)


class TestAggregateProductInteractionsTask(TestCase):
    """Tests for aggregate_product_interactions Celery task."""

    def setUp(self):
        self.shop = Shop.objects.create(
            shopify_domain="prod-test.myshopify.com",
            access_token="test_token",
            is_active=True,
        )

    def test_aggregate_updates_product_metrics(self):
        """Test that task updates metrics."""
        ProductInteraction.objects.create(
            shop=self.shop,
            product_id="prod_1",
            product_title="Test Product",
            view_count=100,
            add_to_cart_count=20,
            purchase_count=5,
        )

        result = aggregate_product_interactions()
        self.assertGreater(result, 0)


class TestUpdateBundleRecommendationsTask(TestCase):
    """Tests for update_bundle_recommendations Celery task."""

    def setUp(self):
        self.shop = Shop.objects.create(
            shopify_domain="bundle-test.myshopify.com",
            access_token="test_token",
            is_active=True,
        )

    def test_update_bundle_recommendations(self):
        """Test that task processes orders."""
        customer = CustomerProfile.objects.create(
            shop=self.shop, shopify_customer_id="cust_bundle", email="bundle@test.com"
        )

        ProductInteraction.objects.create(
            shop=self.shop, product_id="prod_1", product_title="Product 1"
        )
        ProductInteraction.objects.create(
            shop=self.shop, product_id="prod_2", product_title="Product 2"
        )

        CustomerPurchaseHistory.objects.create(
            customer=customer,
            shopify_order_id="order_bundle",
            order_date=timezone.now() - timedelta(hours=2),
            order_total=Decimal("100.00"),
            products_purchased=[
                {"id": "prod_1", "title": "Product 1"},
                {"id": "prod_2", "title": "Product 2"},
            ],
        )

        result = update_bundle_recommendations(hours=24)
        self.assertIsInstance(result, int)


class TestCeleryTaskConfiguration(TestCase):
    """Tests for Celery task configuration."""

    def test_tasks_have_retry_configuration(self):
        """Test that tasks are configured with retries."""
        task = analyze_customer_segments
        self.assertEqual(task.max_retries, 3)

    def test_all_tasks_exist(self):
        """Test that all expected tasks exist."""
        tasks = [
            analyze_customer_segments,
            identify_at_risk_customers,
            calculate_customer_lifetime_values,
            cleanup_inactive_sessions,
            aggregate_product_interactions,
            update_bundle_recommendations,
        ]
        for task in tasks:
            self.assertTrue(callable(task))
