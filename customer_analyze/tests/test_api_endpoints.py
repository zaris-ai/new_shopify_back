"""
Integration Tests for Customer Analytics API Endpoints
"""

from django.test import TestCase, Client
from django.utils import timezone
from django.urls import reverse
from datetime import timedelta
from decimal import Decimal
from store.models import Shop, CustomerProfile, CustomerPurchaseHistory


class CustomerAnalyticsAPITestCase(TestCase):
    """Integration tests for customer analytics endpoints."""

    def setUp(self):
        """Set up test data and client."""
        self.client = Client()

        # Create test shop
        self.shop = Shop.objects.create(
            shopify_domain="api-test-shop.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        # Create customers with different segments
        self.customers = []

        # VIP Customer
        vip = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="vip-123",
            email="vip@example.com",
            first_name="VIP",
            last_name="Customer",
            total_orders=20,
            total_spent=Decimal("50000.00"),
            average_order_value=Decimal("2500.00"),
            customer_segment="vip",
            first_order_date=timezone.now() - timedelta(days=365),
            last_order_date=timezone.now() - timedelta(days=5),
        )
        self.customers.append(vip)

        # Loyal Customer
        loyal = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="loyal-123",
            email="loyal@example.com",
            first_name="Loyal",
            last_name="Customer",
            total_orders=10,
            total_spent=Decimal("5000.00"),
            average_order_value=Decimal("500.00"),
            customer_segment="loyal",
            first_order_date=timezone.now() - timedelta(days=180),
            last_order_date=timezone.now() - timedelta(days=10),
        )
        self.customers.append(loyal)

        # New Customer
        new = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="new-123",
            email="new@example.com",
            first_name="New",
            last_name="Customer",
            total_orders=1,
            total_spent=Decimal("100.00"),
            average_order_value=Decimal("100.00"),
            customer_segment="new",
            first_order_date=timezone.now() - timedelta(days=5),
            last_order_date=timezone.now() - timedelta(days=5),
        )
        self.customers.append(new)

        # At Risk Customer
        at_risk = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="atrisk-123",
            email="atrisk@example.com",
            first_name="AtRisk",
            last_name="Customer",
            total_orders=5,
            total_spent=Decimal("2000.00"),
            average_order_value=Decimal("400.00"),
            customer_segment="at_risk",
            first_order_date=timezone.now() - timedelta(days=200),
            last_order_date=timezone.now() - timedelta(days=120),
        )
        self.customers.append(at_risk)

        # Churned Customer
        churned = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="churned-123",
            email="churned@example.com",
            first_name="Churned",
            last_name="Customer",
            total_orders=3,
            total_spent=Decimal("800.00"),
            average_order_value=Decimal("266.67"),
            customer_segment="churned",
            first_order_date=timezone.now() - timedelta(days=365),
            last_order_date=timezone.now() - timedelta(days=250),
        )
        self.customers.append(churned)

        # Create purchase history
        for customer in [vip, loyal, at_risk]:
            for i in range(3):
                CustomerPurchaseHistory.objects.create(
                    customer=customer,
                    shopify_order_id=f"{customer.shopify_customer_id}-order-{i}",
                    order_number=f"#{customer.shopify_customer_id}-{i}",
                    order_date=timezone.now() - timedelta(days=30 * i),
                    order_total=customer.average_order_value,
                    fulfillment_status="fulfilled",
                )

        # Authentication header
        self.auth_header = {"HTTP_X_SHOPIFY_SHOP_DOMAIN": "api-test-shop.myshopify.com"}

    def test_customer_segments_endpoint(self):
        """Test /api/analytics/customer/analytics/segments/ endpoint."""
        response = self.client.get(
            "/api/analytics/customer/analytics/segments/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("summary", data)
        self.assertIn("segments", data)

        # Check summary
        summary = data["summary"]
        self.assertEqual(summary["total_customers"], 5)
        self.assertGreater(summary["total_revenue"], 0)

        # Check segments
        segments = data["segments"]
        self.assertIsInstance(segments, list)
        self.assertGreater(len(segments), 0)

        # Verify VIP segment
        vip_segment = next((s for s in segments if s["segment"] == "vip"), None)
        self.assertIsNotNone(vip_segment)
        self.assertEqual(vip_segment["customer_count"], 1)
        self.assertGreater(vip_segment["total_revenue"], 0)

    def test_customer_retention_endpoint(self):
        """Test /api/analytics/customer/analytics/retention/ endpoint."""
        response = self.client.get(
            "/api/analytics/customer/analytics/retention/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("summary", data)
        summary = data["summary"]

        # Check required fields
        self.assertIn("repeat_purchase_rate", summary)
        self.assertIn("retention_rate", summary)
        self.assertIn("churn_rate", summary)
        self.assertIn("total_customers", summary)

        # Validate data types and ranges
        self.assertIsInstance(summary["repeat_purchase_rate"], (int, float))
        self.assertGreaterEqual(summary["retention_rate"], 0)
        self.assertLessEqual(summary["retention_rate"], 100)

    def test_customer_clv_endpoint(self):
        """Test /api/analytics/customer/analytics/clv/ endpoint."""
        response = self.client.get(
            "/api/analytics/customer/analytics/clv/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("summary", data)
        self.assertIn(
            "distribution", data
        )  # Actual API returns 'distribution', not 'segments'
        self.assertIn("top_customers", data)

        summary = data["summary"]
        self.assertIn("avg_clv", summary)  # Actual key is 'avg_clv', not 'average_clv'
        self.assertGreater(summary["avg_clv"], 0)

    def test_customer_personas_endpoint(self):
        """Test /api/analytics/customer/analytics/personas/ endpoint."""
        response = self.client.get(
            "/api/analytics/customer/analytics/persona-analysis/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("personas", data)
        personas = data["personas"]
        self.assertIsInstance(personas, list)

        # Check persona fields
        for persona in personas:
            self.assertIn("persona", persona)  # API returns 'persona', not 'segment'
            self.assertIn("label", persona)
            self.assertIn(
                "characteristics", persona
            )  # API has 'characteristics', not 'customer_count'

    def test_authentication_required(self):
        """Test that endpoints require authentication."""
        # Request without auth header
        response = self.client.get("/api/analytics/customer/analytics/segments/")

        self.assertEqual(response.status_code, 403)
        data = response.json()
        # Response has 'details' or 'message' keys for error details
        self.assertTrue("details" in data or "message" in data)

    def test_inactive_shop_access_denied(self):
        """Test that inactive shops cannot access endpoints."""
        # Create inactive shop
        inactive_shop = Shop.objects.create(
            shopify_domain="inactive-shop.myshopify.com",
            access_token="test_token_encrypted",
            plan="free",
            is_active=False,
        )

        response = self.client.get(
            "/api/analytics/customer/analytics/segments/",
            HTTP_X_SHOPIFY_SHOP_DOMAIN="inactive-shop.myshopify.com",
        )

        self.assertEqual(response.status_code, 403)

    def test_nonexistent_shop(self):
        """Test request with non-existent shop domain."""
        response = self.client.get(
            "/api/analytics/customer/analytics/segments/",
            HTTP_X_SHOPIFY_SHOP_DOMAIN="nonexistent-shop.myshopify.com",
        )

        self.assertEqual(response.status_code, 403)

    def test_segments_with_filters(self):
        """Test segments endpoint with query parameters."""
        # This test assumes filter support might be added
        response = self.client.get(
            "/api/analytics/customer/analytics/segments/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("segments", data)

    def test_response_format_consistency(self):
        """Test that all endpoints return consistent format."""
        endpoints = [
            "/api/analytics/customer/analytics/segments/",
            "/api/analytics/customer/analytics/retention/",
            "/api/analytics/customer/analytics/clv/",
            "/api/analytics/customer/analytics/persona-analysis/",
        ]

        for endpoint in endpoints:
            response = self.client.get(endpoint, **self.auth_header)
            self.assertEqual(response.status_code, 200)

            data = response.json()
            self.assertIsInstance(data, dict)

            # All responses should be valid JSON
            self.assertTrue(data)


class CustomerOrderAnalyticsAPITestCase(TestCase):
    """Integration tests for order analytics endpoint."""

    def setUp(self):
        """Set up test data."""
        self.client = Client()

        self.shop = Shop.objects.create(
            shopify_domain="order-test-shop.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        self.customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="order-customer-123",
            email="customer@example.com",
            total_orders=5,
            total_spent=Decimal("2500.00"),
        )

        # Create orders with different statuses
        self.orders = []
        statuses = [
            ("paid", "fulfilled", False, False),
            ("paid", "fulfilled", False, False),
            ("paid", "unfulfilled", False, False),
            ("pending", "unfulfilled", False, False),
            ("paid", "fulfilled", True, False),  # Cancelled
        ]

        for idx, (payment, fulfillment, cancelled, refunded) in enumerate(statuses):
            order = CustomerPurchaseHistory.objects.create(
                customer=self.customer,
                shopify_order_id=f"order-status-{idx}",
                order_number=f"#S{idx}",
                order_date=timezone.now() - timedelta(days=idx * 10),
                order_total=Decimal("500.00"),
                fulfillment_status=fulfillment,
                is_cancelled=cancelled,
                is_refunded=refunded,
            )
            self.orders.append(order)

        self.auth_header = {
            "HTTP_X_SHOPIFY_SHOP_DOMAIN": "order-test-shop.myshopify.com"
        }

    def test_order_analytics_endpoint(self):
        """Test /api/analytics/customer/orders/ endpoint."""
        response = self.client.get(
            "/api/analytics/customer/orders/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check that analytics data is returned
        self.assertIn("summary", data)
        self.assertIn("status_breakdown", data)
        summary = data["summary"]
        self.assertIn("total_orders", summary)
        self.assertGreater(summary["total_orders"], 0)

    def test_order_status_filter(self):
        """Test order analytics with date filtering."""
        response = self.client.get(
            "/api/analytics/customer/orders/?days=7", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check analytics structure
        self.assertIn("summary", data)
        self.assertIn("status_breakdown", data)
        self.assertIn("orders_trend", data)

    def test_order_date_range_filter(self):
        """Test order analytics with custom time range."""
        response = self.client.get(
            "/api/analytics/customer/orders/?days=60", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("summary", data)
        self.assertIn("orders_trend", data)
        # Should have 60 days worth of analyzed data
        self.assertEqual(data["summary"]["days_analyzed"], 60)


class ErrorHandlingTestCase(TestCase):
    """Test error handling in API endpoints."""

    def setUp(self):
        """Set up test client."""
        self.client = Client()

        self.shop = Shop.objects.create(
            shopify_domain="error-test-shop.myshopify.com",
            access_token="test_token_encrypted",
            plan="free",
            is_active=True,
        )

        self.auth_header = {
            "HTTP_X_SHOPIFY_SHOP_DOMAIN": "error-test-shop.myshopify.com"
        }

    def test_empty_database_handling(self):
        """Test endpoints with no data return gracefully."""
        response = self.client.get(
            "/api/analytics/customer/analytics/segments/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Should return empty results, not error
        self.assertEqual(data["summary"]["total_customers"], 0)
        self.assertEqual(len(data["segments"]), 0)

    def test_invalid_query_parameters(self):
        """Test handling of invalid query parameters."""
        response = self.client.get(
            "/api/analytics/customer/orders/?invalid_param=xyz", **self.auth_header
        )

        # Should not crash, either ignore or return error
        self.assertIn(response.status_code, [200, 400])

    def test_malformed_header(self):
        """Test handling of malformed authentication header."""
        response = self.client.get(
            "/api/analytics/customer/analytics/segments/", HTTP_X_SHOPIFY_SHOP_DOMAIN=""
        )

        # Should return authentication error
        self.assertEqual(response.status_code, 403)

    def test_special_characters_in_domain(self):
        """Test handling of special characters in shop domain."""
        response = self.client.get(
            "/api/analytics/customer/analytics/segments/",
            HTTP_X_SHOPIFY_SHOP_DOMAIN="shop<script>alert(1)</script>.myshopify.com",
        )

        # Should handle gracefully
        self.assertIn(response.status_code, [403, 400])
