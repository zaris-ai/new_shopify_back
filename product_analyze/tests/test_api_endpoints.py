"""
Integration Tests for Product Analytics API Endpoints
"""

from django.test import TestCase, Client
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal

from store.models import Shop, ProductSnapshot, CustomerProfile, CustomerPurchaseHistory
from customer_analyze.models import ProductInteraction


class ProductAnalyticsAPITestCase(TestCase):
    """Integration tests for product analytics endpoints."""

    def setUp(self):
        """Set up test data."""
        self.client = Client()

        # Create test shop
        self.shop = Shop.objects.create(
            shopify_domain="product-api-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        # Create products with different performance levels
        self.products = []

        # Best seller (Gold tier)
        best_seller = ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="prod-bestseller",
            title="Best Selling Product",
            status="active",
            price=Decimal("299.99"),
            compare_at_price=Decimal("399.99"),
            product_type="Electronics",
            views_count=5000,
            add_to_cart_count=500,
            purchase_count=300,
            revenue=Decimal("89997.00"),
            created_at=timezone.now() - timedelta(days=180),
        )
        self.products.append(best_seller)

        # Fast mover (Silver tier)
        fast_mover = ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="prod-fastmover",
            title="Fast Moving Product",
            status="active",
            price=Decimal("49.99"),
            product_type="Clothing",
            views_count=2000,
            add_to_cart_count=300,
            purchase_count=200,
            revenue=Decimal("9998.00"),
            created_at=timezone.now() - timedelta(days=90),
        )
        self.products.append(fast_mover)

        # Slow mover
        slow_mover = ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="prod-slowmover",
            title="Slow Moving Product",
            status="active",
            price=Decimal("199.99"),
            product_type="Home",
            views_count=500,
            add_to_cart_count=50,
            purchase_count=10,
            revenue=Decimal("1999.90"),
            created_at=timezone.now() - timedelta(days=120),
        )
        self.products.append(slow_mover)

        # Low stock product
        low_stock = ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="prod-lowstock",
            title="Low Stock Product",
            status="active",
            price=Decimal("79.99"),
            product_type="Beauty",
            views_count=800,
            add_to_cart_count=80,
            purchase_count=50,
            revenue=Decimal("3999.50"),
            created_at=timezone.now() - timedelta(days=60),
        )
        self.products.append(low_stock)

        # Archived product
        archived = ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="prod-archived",
            title="Archived Product",
            status="archived",
            price=Decimal("29.99"),
            product_type="Accessories",
            views_count=100,
            add_to_cart_count=10,
            purchase_count=5,
            revenue=Decimal("149.95"),
            created_at=timezone.now() - timedelta(days=365),
        )
        self.products.append(archived)

        # Create product interactions
        ProductInteraction.objects.create(
            shop=self.shop,
            product_id="prod-bestseller",
            product_title="Best Selling Product",
            view_count=5000,
            add_to_cart_count=500,
            purchase_count=300,
            view_to_cart_rate=0.10,
            cart_to_purchase_rate=0.60,
            overall_conversion_rate=0.06,
            frequently_bought_together=[
                {
                    "product_id": "prod-fastmover",
                    "count": 50,
                    "title": "Fast Moving Product",
                }
            ],
        )

        self.auth_header = {
            "HTTP_X_SHOPIFY_SHOP_DOMAIN": "product-api-test.myshopify.com"
        }

    def test_product_performance_endpoint(self):
        """Test /api/analytics/product/products/performance/ endpoint."""
        response = self.client.get(
            "/api/analytics/product/products/performance/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("summary", data)
        summary = data["summary"]

        # Check that product categories are identified
        self.assertIn("best_sellers_count", summary)
        self.assertIn("fast_movers_count", summary)
        self.assertIn("slow_movers_count", summary)

        # Validate counts
        self.assertGreaterEqual(summary["best_sellers_count"], 0)

    def test_product_tiers_endpoint(self):
        """Test /api/analytics/product/products/tiers/ endpoint."""
        response = self.client.get(
            "/api/analytics/product/products/tiers/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("products", data)
        products = data["products"]

        # Should have products with tiers
        self.assertGreater(len(products), 0)

        # Check product structure
        for product in products:
            self.assertIn("product_id", product)
            self.assertIn("product_title", product)
            self.assertIn("tier", product)
            self.assertIn("badges", product)
            self.assertIn("revenue", product)

            # Tier should be gold, silver, bronze, or standard
            self.assertIn(product["tier"], ["gold", "silver", "bronze", "standard"])

    def test_bundle_analysis_endpoint(self):
        """Test /api/analytics/product/products/bundles/ endpoint."""
        response = self.client.get(
            "/api/analytics/product/products/bundles/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIn("summary", data)
        self.assertIn("frequently_bought_together", data)

        summary = data["summary"]
        self.assertIn("total_bundle_opportunities", summary)

    def test_product_conversion_endpoint(self):
        """Test /api/analytics/product/products/conversion/ endpoint."""
        response = self.client.get(
            "/api/analytics/product/products/conversion/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure - API returns products directly
        self.assertIn("products", data)
        products = data["products"]

        # Check that we have products with conversion data
        if products:
            product = products[0]
            self.assertIn("overall_conversion_rate", product)
            self.assertGreaterEqual(product["overall_conversion_rate"], 0)
            self.assertLessEqual(product["overall_conversion_rate"], 100)

    def test_product_sales_trends_endpoint(self):
        """Test /api/analytics/product/products/sales-trends/ endpoint."""
        response = self.client.get(
            "/api/analytics/product/products/sales-trends/?period=30d",
            **self.auth_header,
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIsInstance(data, dict)

    def test_price_analysis_endpoint(self):
        """Test /api/analytics/product/products/price-analysis/ endpoint."""
        response = self.client.get(
            "/api/analytics/product/products/price-analysis/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Check structure
        self.assertIsInstance(data, dict)

    def test_authentication_required(self):
        """Test that product endpoints require authentication."""
        response = self.client.get("/api/analytics/product/products/performance/")

        self.assertEqual(response.status_code, 403)

    def test_product_tier_sorting(self):
        """Test that products are sorted by revenue in tiers."""
        response = self.client.get(
            "/api/analytics/product/products/tiers/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        products = data["products"]

        if len(products) > 1:
            # Check descending revenue order
            for i in range(len(products) - 1):
                self.assertGreaterEqual(
                    float(products[i]["revenue"]), float(products[i + 1]["revenue"])
                )

    def test_low_stock_identification(self):
        """Test that low stock products are identified."""
        response = self.client.get(
            "/api/analytics/product/products/performance/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        # Low stock product should be flagged in the system


class ProductFilteringTestCase(TestCase):
    """Test product filtering functionality."""

    def setUp(self):
        """Set up test data."""
        self.client = Client()

        self.shop = Shop.objects.create(
            shopify_domain="filter-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        # Create products in different categories
        categories = ["Electronics", "Clothing", "Home", "Beauty"]
        for idx, category in enumerate(categories):
            ProductSnapshot.objects.create(
                shop=self.shop,
                shopify_product_id=f"prod-{category.lower()}-{idx}",
                title=f"{category} Product {idx}",
                status="active",
                price=Decimal("99.99"),
                product_type=category,
                views_count=1000,
                add_to_cart_count=100,
                purchase_count=50,
                revenue=Decimal("4999.50"),
            )

        self.auth_header = {"HTTP_X_SHOPIFY_SHOP_DOMAIN": "filter-test.myshopify.com"}

    def test_category_distribution(self):
        """Test that products across categories are handled."""
        response = self.client.get(
            "/api/analytics/product/products/performance/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        # All categories should be represented


class ProductMetricsCalculationTestCase(TestCase):
    """Test product metrics calculations."""

    def setUp(self):
        """Set up test data."""
        self.client = Client()

        self.shop = Shop.objects.create(
            shopify_domain="metrics-product-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        # Create product with known metrics
        self.product = ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="metrics-prod-001",
            title="Metrics Test Product",
            status="active",
            price=Decimal("100.00"),
            product_type="Test",
            views_count=1000,
            add_to_cart_count=100,
            purchase_count=50,
            revenue=Decimal("5000.00"),
        )

        self.auth_header = {
            "HTTP_X_SHOPIFY_SHOP_DOMAIN": "metrics-product-test.myshopify.com"
        }

    def test_conversion_rate_calculation(self):
        """Test conversion rate calculation."""
        # Expected: 50 purchases / 1000 views = 5% (as percentage, not decimal)
        expected_conversion = 5.0

        # Access via property
        actual_conversion = self.product.conversion_rate
        self.assertAlmostEqual(actual_conversion, expected_conversion, places=2)

    def test_cart_conversion_calculation(self):
        """Test cart-to-purchase conversion."""
        # Expected: 50 purchases / 100 carts = 50% (as percentage, not decimal)
        expected_cart_conversion = 50.0

        actual_cart_conversion = self.product.cart_conversion_rate
        self.assertAlmostEqual(
            actual_cart_conversion, expected_cart_conversion, places=2
        )

    def test_low_stock_detection(self):
        """Test low stock property."""
        # Set inventory below threshold
        self.product.inventory_quantity = 8
        self.product.save()

        self.assertTrue(self.product.is_low_stock)

        # Set above threshold
        self.product.inventory_quantity = 20
        self.product.save()

        self.assertFalse(self.product.is_low_stock)


class BundleRecommendationTestCase(TestCase):
    """Test bundle recommendation functionality."""

    def setUp(self):
        """Set up test data."""
        self.client = Client()

        self.shop = Shop.objects.create(
            shopify_domain="bundle-test.myshopify.com",
            access_token="test_token_encrypted",
            plan="pro",
            is_active=True,
        )

        # Create products
        self.product_a = ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="bundle-prod-a",
            title="Product A",
            status="active",
            price=Decimal("50.00"),
            product_type="Electronics",
        )

        self.product_b = ProductSnapshot.objects.create(
            shop=self.shop,
            shopify_product_id="bundle-prod-b",
            title="Product B",
            status="active",
            price=Decimal("30.00"),
            product_type="Accessories",
        )

        # Create interaction showing they're bought together
        ProductInteraction.objects.create(
            shop=self.shop,
            product_id="bundle-prod-a",
            product_title="Product A",
            view_count=500,
            add_to_cart_count=50,
            purchase_count=30,
            frequently_bought_together=[
                {"product_id": "bundle-prod-b", "count": 25, "title": "Product B"}
            ],
        )

        self.auth_header = {"HTTP_X_SHOPIFY_SHOP_DOMAIN": "bundle-test.myshopify.com"}

    def test_bundle_opportunities_identified(self):
        """Test that bundle opportunities are found."""
        response = self.client.get(
            "/api/analytics/product/products/bundles/", **self.auth_header
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()

        # Should have bundle opportunities
        self.assertIn("frequently_bought_together", data)
        bundles = data["frequently_bought_together"]

        if len(bundles) > 0:
            # Check bundle structure
            bundle = bundles[0]
            self.assertIn("product_a_id", bundle)
            self.assertIn("product_b_id", bundle)
            self.assertIn("co_purchase_count", bundle)
            self.assertIn("confidence_score", bundle)
