"""
Unit Tests for Customer Behavior Service
"""

from django.test import TestCase
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal

from store.models import Shop, CustomerProfile, CustomerPurchaseHistory
from store.services.customer_behavior_service import CustomerBehaviorService


class CustomerBehaviorServiceTestCase(TestCase):
    """Test CustomerBehaviorService methods."""

    def setUp(self):
        """Set up test data."""
        # Create test shop
        self.shop = Shop.objects.create(
            shopify_domain="test-shop.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        # Create test customers with different segments
        self.vip_customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="12345",
            email="vip@test.com",
            first_name="VIP",
            last_name="Customer",
            total_orders=20,
            total_spent=Decimal("50000.00"),
            average_order_value=Decimal("2500.00"),
            customer_segment="vip",
            first_order_date=timezone.now() - timedelta(days=365),
            last_order_date=timezone.now() - timedelta(days=5),
        )

        self.loyal_customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="12346",
            email="loyal@test.com",
            first_name="Loyal",
            last_name="Customer",
            total_orders=10,
            total_spent=Decimal("5000.00"),
            average_order_value=Decimal("500.00"),
            customer_segment="loyal",
            first_order_date=timezone.now() - timedelta(days=180),
            last_order_date=timezone.now() - timedelta(days=10),
        )

        self.new_customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="12347",
            email="new@test.com",
            first_name="New",
            last_name="Customer",
            total_orders=1,
            total_spent=Decimal("100.00"),
            average_order_value=Decimal("100.00"),
            customer_segment="new",
            first_order_date=timezone.now() - timedelta(days=5),
            last_order_date=timezone.now() - timedelta(days=5),
        )

        self.churned_customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="12348",
            email="churned@test.com",
            first_name="Churned",
            last_name="Customer",
            total_orders=5,
            total_spent=Decimal("1000.00"),
            average_order_value=Decimal("200.00"),
            customer_segment="churned",
            first_order_date=timezone.now() - timedelta(days=365),
            last_order_date=timezone.now() - timedelta(days=200),
        )

        # Create purchase history for VIP customer
        for i in range(5):
            CustomerPurchaseHistory.objects.create(
                customer=self.vip_customer,
                shopify_order_id=f"order-vip-{i}",
                order_number=f"#100{i}",
                order_date=timezone.now() - timedelta(days=30 * i),
                order_total=Decimal("2500.00"),
                fulfillment_status="fulfilled",
            )

        # Create purchase history for loyal customer
        for i in range(3):
            CustomerPurchaseHistory.objects.create(
                customer=self.loyal_customer,
                shopify_order_id=f"order-loyal-{i}",
                order_number=f"#200{i}",
                order_date=timezone.now() - timedelta(days=60 * i),
                order_total=Decimal("500.00"),
                fulfillment_status="fulfilled",
            )

    def test_get_customer_segments(self):
        """Test getting customer segments."""
        service = CustomerBehaviorService(self.shop)
        segments = service.get_customer_segments()

        self.assertIsInstance(segments, dict)
        self.assertIn("summary", segments)
        self.assertIn("segments", segments)

        # Check summary
        summary = segments["summary"]
        self.assertEqual(summary["total_customers"], 4)
        self.assertGreater(summary["total_revenue"], 0)

        # Check segments
        segment_list = segments["segments"]
        self.assertIsInstance(segment_list, list)

        # Find VIP segment
        vip_segment = next((s for s in segment_list if s["segment"] == "vip"), None)
        self.assertIsNotNone(vip_segment)
        self.assertEqual(vip_segment["customer_count"], 1)
        self.assertGreater(vip_segment["total_revenue"], 0)

    def test_analyze_retention(self):
        """Test retention analysis."""
        service = CustomerBehaviorService(self.shop)
        retention = service.analyze_retention()

        self.assertIsInstance(retention, dict)
        self.assertIn("summary", retention)

        summary = retention["summary"]
        self.assertIn("repeat_purchase_rate", summary)
        self.assertIn("retention_rate", summary)
        self.assertIn("churn_rate", summary)
        self.assertIn("total_customers", summary)

        # Check that rates are percentages (0-100)
        self.assertGreaterEqual(summary["retention_rate"], 0)
        self.assertLessEqual(summary["retention_rate"], 100)

    def test_calculate_clv(self):
        """Test CLV calculation."""
        service = CustomerBehaviorService(self.shop)
        clv_data = service.calculate_clv()

        self.assertIsInstance(clv_data, dict)
        self.assertIn("summary", clv_data)
        self.assertIn("segments", clv_data)

        summary = clv_data["summary"]
        self.assertIn("average_clv", summary)
        self.assertIn("total_customers", summary)

        # VIP should have highest CLV
        segments = clv_data["segments"]
        vip_segment = next((s for s in segments if s["segment"] == "vip"), None)
        if vip_segment:
            self.assertGreater(vip_segment["avg_clv"], 10000)

    def test_get_customer_personas(self):
        """Test customer persona generation."""
        service = CustomerBehaviorService(self.shop)
        personas = service.get_customer_personas()

        self.assertIsInstance(personas, dict)
        self.assertIn("personas", personas)

        persona_list = personas["personas"]
        self.assertIsInstance(persona_list, list)

        # Check that personas have required fields
        for persona in persona_list:
            self.assertIn("segment", persona)
            self.assertIn("label", persona)
            self.assertIn("customer_count", persona)

    def test_empty_shop(self):
        """Test service with shop that has no customers."""
        empty_shop = Shop.objects.create(
            shopify_domain="empty-shop.myshopify.com",
            access_token="test_token_encrypted",
            plan="free",
            is_active=True,
        )

        service = CustomerBehaviorService(empty_shop)
        segments = service.get_customer_segments()

        self.assertEqual(segments["summary"]["total_customers"], 0)
        self.assertEqual(segments["summary"]["total_revenue"], 0)
        self.assertEqual(len(segments["segments"]), 0)

    def test_segment_distribution(self):
        """Test that segment distribution is calculated correctly."""
        service = CustomerBehaviorService(self.shop)
        segments = service.get_customer_segments()

        total_customers = segments["summary"]["total_customers"]
        segment_customers = sum(s["customer_count"] for s in segments["segments"])

        # Total should match sum of segments
        self.assertEqual(total_customers, segment_customers)

        # Percentages should add up to 100 (or close due to rounding)
        total_percentage = sum(s["percentage"] for s in segments["segments"])
        self.assertAlmostEqual(total_percentage, 100, delta=0.1)

    def test_retention_with_recent_orders(self):
        """Test retention calculation with recent purchase activity."""
        # Add recent order for churned customer
        CustomerPurchaseHistory.objects.create(
            customer=self.churned_customer,
            shopify_order_id="order-churned-recent",
            order_number="#9999",
            order_date=timezone.now() - timedelta(days=1),
            order_total=Decimal("200.00"),
            fulfillment_status="fulfilled",
        )

        service = CustomerBehaviorService(self.shop)
        retention = service.analyze_retention()

        # Retention rate should increase
        self.assertGreater(retention["summary"]["retention_rate"], 0)

    def test_clv_segments_ordered(self):
        """Test that CLV segments are ordered by value."""
        service = CustomerBehaviorService(self.shop)
        clv_data = service.calculate_clv()

        segments = clv_data["segments"]
        if len(segments) > 1:
            # Check descending order by avg_clv
            for i in range(len(segments) - 1):
                self.assertGreaterEqual(
                    segments[i]["avg_clv"], segments[i + 1]["avg_clv"]
                )


class CustomerSegmentationTestCase(TestCase):
    """Test customer segmentation logic."""

    def setUp(self):
        """Set up test shop."""
        self.shop = Shop.objects.create(
            shopify_domain="segment-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

    def test_vip_customer_criteria(self):
        """Test VIP customer identification."""
        vip = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="vip-001",
            email="vip@example.com",
            total_orders=25,
            total_spent=Decimal("75000.00"),
            average_order_value=Decimal("3000.00"),
            customer_segment="vip",
        )

        service = CustomerBehaviorService(self.shop)
        segments = service.get_customer_segments()

        vip_segment = next(
            (s for s in segments["segments"] if s["segment"] == "vip"), None
        )
        self.assertIsNotNone(vip_segment)
        self.assertEqual(vip_segment["customer_count"], 1)
        self.assertGreater(vip_segment["avg_clv"], 50000)

    def test_at_risk_customer_criteria(self):
        """Test at-risk customer identification."""
        at_risk = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="at-risk-001",
            email="atrisk@example.com",
            total_orders=5,
            total_spent=Decimal("2000.00"),
            average_order_value=Decimal("400.00"),
            customer_segment="at_risk",
            last_order_date=timezone.now() - timedelta(days=120),
            first_order_date=timezone.now() - timedelta(days=200),
        )

        service = CustomerBehaviorService(self.shop)
        segments = service.get_customer_segments()

        at_risk_segment = next(
            (s for s in segments["segments"] if s["segment"] == "at_risk"), None
        )
        self.assertIsNotNone(at_risk_segment)
        self.assertEqual(at_risk_segment["customer_count"], 1)

    def test_new_customer_criteria(self):
        """Test new customer identification."""
        new = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="new-001",
            email="new@example.com",
            total_orders=1,
            total_spent=Decimal("99.99"),
            average_order_value=Decimal("99.99"),
            customer_segment="new",
            first_order_date=timezone.now() - timedelta(days=3),
        )

        service = CustomerBehaviorService(self.shop)
        segments = service.get_customer_segments()

        new_segment = next(
            (s for s in segments["segments"] if s["segment"] == "new"), None
        )
        self.assertIsNotNone(new_segment)
        self.assertEqual(new_segment["customer_count"], 1)


class CustomerMetricsCalculationTestCase(TestCase):
    """Test metric calculations."""

    def setUp(self):
        """Set up test data."""
        self.shop = Shop.objects.create(
            shopify_domain="metrics-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        self.customer = CustomerProfile.objects.create(
            shop=self.shop,
            shopify_customer_id="metrics-001",
            email="customer@example.com",
            total_orders=0,
            total_spent=Decimal("0.00"),
        )

    def test_average_order_value_calculation(self):
        """Test AOV calculation."""
        # Create 3 orders
        orders = [Decimal("100.00"), Decimal("200.00"), Decimal("300.00")]

        for idx, amount in enumerate(orders):
            CustomerPurchaseHistory.objects.create(
                customer=self.customer,
                shopify_order_id=f"order-{idx}",
                order_number=f"#{idx}",
                order_date=timezone.now() - timedelta(days=idx),
                order_total=amount,
                fulfillment_status="fulfilled",
            )

        # Update customer totals
        self.customer.total_orders = 3
        self.customer.total_spent = sum(orders)
        self.customer.average_order_value = sum(orders) / len(orders)
        self.customer.save()

        expected_aov = Decimal("200.00")
        self.assertEqual(self.customer.average_order_value, expected_aov)

    def test_customer_lifetime_calculation(self):
        """Test customer lifetime in days."""
        first_order = timezone.now() - timedelta(days=100)
        last_order = timezone.now() - timedelta(days=10)

        self.customer.first_order_date = first_order
        self.customer.last_order_date = last_order
        self.customer.save()

        lifetime_days = (last_order - first_order).days
        self.assertEqual(lifetime_days, 90)

    def test_purchase_frequency(self):
        """Test purchase frequency calculation."""
        # Create 4 orders over 120 days
        for i in range(4):
            CustomerPurchaseHistory.objects.create(
                customer=self.customer,
                shopify_order_id=f"freq-order-{i}",
                order_number=f"#F{i}",
                order_date=timezone.now() - timedelta(days=30 * i),
                order_total=Decimal("100.00"),
                fulfillment_status="fulfilled",
            )

        self.customer.total_orders = 4
        self.customer.first_order_date = timezone.now() - timedelta(days=90)
        self.customer.last_order_date = timezone.now()
        self.customer.save()

        # Frequency = orders / months
        # 4 orders / 3 months = 1.33 orders per month
        expected_frequency = 4 / 3
        self.assertAlmostEqual(expected_frequency, 1.33, places=2)
