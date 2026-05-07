"""
Tests for ProductSalesMetricsService (Task 2).

Covers all required acceptance criteria:
 1. Basic revenue and purchase count
 2. Multiple orders same product
 3. Multiple products
 4. Cancelled order excluded
 5. Refunded order excluded
 6. Recompute is idempotent
 7. Reset stale metrics
 8. Missing product snapshot
 9. Invalid line item data
10. Legacy GID fallback
11. Cross-shop isolation
12. sync_shop_orders calls recompute_for_shop
"""

from decimal import Decimal
from unittest.mock import patch, MagicMock, call
from django.test import TestCase
from django.utils import timezone

from store.models import Shop, ProductSnapshot, CustomerProfile, CustomerPurchaseHistory
from store.services.product_sales_metrics_service import ProductSalesMetricsService


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_shop(domain="test.myshopify.com"):
    return Shop.objects.create(
        shopify_domain=domain,
        access_token="tok",
        is_active=True,
    )


def make_customer(shop, customer_id="1001"):
    return CustomerProfile.objects.create(
        shop=shop,
        shopify_customer_id=customer_id,
        email=f"customer-{customer_id}@example.com",
    )


def make_product(shop, product_id, price="10.00"):
    return ProductSnapshot.objects.create(
        shop=shop,
        shopify_product_id=product_id,
        title=f"Product {product_id}",
        price=Decimal(price),
    )


def make_order(customer, order_id, products_purchased,
               is_cancelled=False, is_refunded=False):
    return CustomerPurchaseHistory.objects.create(
        customer=customer,
        shopify_order_id=str(order_id),
        order_number=f"#{order_id}",
        order_date=timezone.now(),
        order_total=Decimal("0"),
        products_purchased=products_purchased,
        is_cancelled=is_cancelled,
        is_refunded=is_refunded,
    )


# ---------------------------------------------------------------------------
# 1. Basic revenue and purchase count
# ---------------------------------------------------------------------------

class TestBasicRevenueAndPurchaseCount(TestCase):
    def test_single_line_item(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "111")
        make_order(customer, "ORD-1", [
            {"id": "111", "title": "Widget", "price": "10.00", "quantity": 2}
        ])

        result = ProductSalesMetricsService.recompute_for_shop(shop)

        snap = ProductSnapshot.objects.get(shop=shop, shopify_product_id="111")
        self.assertEqual(snap.purchase_count, 2)
        self.assertEqual(snap.revenue, Decimal("20.00"))
        self.assertEqual(result["orders_scanned"], 1)
        self.assertEqual(result["products_updated"], 1)
        self.assertEqual(result["products_seen"], 1)
        self.assertEqual(result["total_units"], 2)
        self.assertAlmostEqual(result["total_revenue"], 20.0)


# ---------------------------------------------------------------------------
# 2. Multiple orders — same product
# ---------------------------------------------------------------------------

class TestMultipleOrdersSameProduct(TestCase):
    def test_totals_accumulated(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "222")
        make_order(customer, "ORD-1", [
            {"id": "222", "title": "Gadget", "price": "5.00", "quantity": 3}
        ])
        make_order(customer, "ORD-2", [
            {"id": "222", "title": "Gadget", "price": "5.00", "quantity": 2}
        ])

        ProductSalesMetricsService.recompute_for_shop(shop)

        snap = ProductSnapshot.objects.get(shop=shop, shopify_product_id="222")
        self.assertEqual(snap.purchase_count, 5)
        self.assertEqual(snap.revenue, Decimal("25.00"))


# ---------------------------------------------------------------------------
# 3. Multiple products
# ---------------------------------------------------------------------------

class TestMultipleProducts(TestCase):
    def test_each_product_gets_correct_totals(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "AAA")
        make_product(shop, "BBB")
        make_order(customer, "ORD-1", [
            {"id": "AAA", "title": "Alpha", "price": "10.00", "quantity": 1},
            {"id": "BBB", "title": "Beta",  "price": "20.00", "quantity": 3},
        ])

        ProductSalesMetricsService.recompute_for_shop(shop)

        snap_a = ProductSnapshot.objects.get(shop=shop, shopify_product_id="AAA")
        snap_b = ProductSnapshot.objects.get(shop=shop, shopify_product_id="BBB")
        self.assertEqual(snap_a.purchase_count, 1)
        self.assertEqual(snap_a.revenue, Decimal("10.00"))
        self.assertEqual(snap_b.purchase_count, 3)
        self.assertEqual(snap_b.revenue, Decimal("60.00"))


# ---------------------------------------------------------------------------
# 4. Cancelled order excluded
# ---------------------------------------------------------------------------

class TestCancelledOrderExcluded(TestCase):
    def test_cancelled_order_not_counted(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "333")
        make_order(customer, "ORD-CANCEL", [
            {"id": "333", "price": "15.00", "quantity": 4}
        ], is_cancelled=True)

        ProductSalesMetricsService.recompute_for_shop(shop)

        snap = ProductSnapshot.objects.get(shop=shop, shopify_product_id="333")
        self.assertEqual(snap.purchase_count, 0)
        self.assertEqual(snap.revenue, Decimal("0"))


# ---------------------------------------------------------------------------
# 5. Refunded order excluded
# ---------------------------------------------------------------------------

class TestRefundedOrderExcluded(TestCase):
    def test_refunded_order_not_counted(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "444")
        make_order(customer, "ORD-REFUND", [
            {"id": "444", "price": "8.00", "quantity": 5}
        ], is_refunded=True)

        ProductSalesMetricsService.recompute_for_shop(shop)

        snap = ProductSnapshot.objects.get(shop=shop, shopify_product_id="444")
        self.assertEqual(snap.purchase_count, 0)
        self.assertEqual(snap.revenue, Decimal("0"))


# ---------------------------------------------------------------------------
# 6. Recompute is idempotent
# ---------------------------------------------------------------------------

class TestIdempotency(TestCase):
    def test_double_run_same_result(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "555")
        make_order(customer, "ORD-1", [
            {"id": "555", "price": "9.00", "quantity": 3}
        ])

        ProductSalesMetricsService.recompute_for_shop(shop)
        ProductSalesMetricsService.recompute_for_shop(shop)

        snap = ProductSnapshot.objects.get(shop=shop, shopify_product_id="555")
        self.assertEqual(snap.purchase_count, 3)
        self.assertEqual(snap.revenue, Decimal("27.00"))


# ---------------------------------------------------------------------------
# 7. Reset stale metrics
# ---------------------------------------------------------------------------

class TestResetStaleMetrics(TestCase):
    def test_stale_metrics_zeroed_when_no_valid_orders(self):
        shop = make_shop()
        snap = make_product(shop, "666")
        # Pre-populate stale values
        ProductSnapshot.objects.filter(pk=snap.pk).update(
            revenue=Decimal("999.00"), purchase_count=99
        )
        # No valid orders exist

        ProductSalesMetricsService.recompute_for_shop(shop)

        snap.refresh_from_db()
        self.assertEqual(snap.purchase_count, 0)
        self.assertEqual(snap.revenue, Decimal("0"))


# ---------------------------------------------------------------------------
# 8. Missing product snapshot
# ---------------------------------------------------------------------------

class TestMissingProductSnapshot(TestCase):
    def test_no_crash_and_missing_count(self):
        shop = make_shop()
        customer = make_customer(shop)
        # No ProductSnapshot created for product "GHOST"
        make_order(customer, "ORD-1", [
            {"id": "GHOST", "price": "10.00", "quantity": 1}
        ])

        result = ProductSalesMetricsService.recompute_for_shop(shop)

        self.assertEqual(result["products_missing_snapshot"], 1)
        self.assertEqual(result["products_updated"], 0)

    def test_valid_product_still_updated_when_some_missing(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "REAL")
        make_order(customer, "ORD-1", [
            {"id": "REAL",  "price": "10.00", "quantity": 1},
            {"id": "GHOST", "price": "10.00", "quantity": 1},
        ])

        result = ProductSalesMetricsService.recompute_for_shop(shop)

        self.assertEqual(result["products_missing_snapshot"], 1)
        self.assertEqual(result["products_updated"], 1)
        snap = ProductSnapshot.objects.get(shop=shop, shopify_product_id="REAL")
        self.assertEqual(snap.purchase_count, 1)


# ---------------------------------------------------------------------------
# 9. Invalid line item data
# ---------------------------------------------------------------------------

class TestInvalidLineItemData(TestCase):
    """Service must not crash on any badly-formed line item."""

    def _run(self, items):
        shop = make_shop()
        customer = make_customer(shop)
        make_order(customer, "ORD-BAD", items)
        # Should not raise
        result = ProductSalesMetricsService.recompute_for_shop(shop)
        return result

    def test_missing_product_id(self):
        result = self._run([{"price": "5.00", "quantity": 1}])
        self.assertEqual(result["products_seen"], 0)

    def test_none_product_id(self):
        result = self._run([{"id": None, "price": "5.00", "quantity": 1}])
        self.assertEqual(result["products_seen"], 0)

    def test_invalid_price_string(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "P1")
        make_order(customer, "ORD-BAD", [
            {"id": "P1", "price": "not-a-number", "quantity": 2}
        ])
        result = ProductSalesMetricsService.recompute_for_shop(shop)
        self.assertEqual(result["products_seen"], 0)

    def test_none_price(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "P2")
        make_order(customer, "ORD-BAD", [
            {"id": "P2", "price": None, "quantity": 2}
        ])
        result = ProductSalesMetricsService.recompute_for_shop(shop)
        # price None → 0, quantity 2 > 0 → revenue 0, count 2
        snap = ProductSnapshot.objects.get(shop=shop, shopify_product_id="P2")
        self.assertEqual(snap.purchase_count, 2)
        self.assertEqual(snap.revenue, Decimal("0"))

    def test_invalid_quantity_string(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "P3")
        make_order(customer, "ORD-BAD", [
            {"id": "P3", "price": "5.00", "quantity": "bad"}
        ])
        result = ProductSalesMetricsService.recompute_for_shop(shop)
        self.assertEqual(result["products_seen"], 0)

    def test_zero_quantity_skipped(self):
        shop = make_shop()
        customer = make_customer(shop)
        make_product(shop, "P4")
        make_order(customer, "ORD-BAD", [
            {"id": "P4", "price": "5.00", "quantity": 0}
        ])
        result = ProductSalesMetricsService.recompute_for_shop(shop)
        snap = ProductSnapshot.objects.get(shop=shop, shopify_product_id="P4")
        self.assertEqual(snap.purchase_count, 0)
        self.assertEqual(snap.revenue, Decimal("0"))

    def test_non_list_products_purchased(self):
        shop = make_shop()
        customer = make_customer(shop)
        order = CustomerPurchaseHistory.objects.create(
            customer=customer,
            shopify_order_id="BAD-1",
            order_number="#BAD-1",
            order_date=timezone.now(),
            order_total=Decimal("0"),
            products_purchased="not-a-list",  # intentionally wrong type
        )
        # Should not crash
        result = ProductSalesMetricsService.recompute_for_shop(shop)
        self.assertEqual(result["orders_scanned"], 1)
        self.assertEqual(result["products_seen"], 0)

    def test_non_dict_items_in_list(self):
        result = self._run(["string-item", 42, None])
        self.assertEqual(result["products_seen"], 0)


# ---------------------------------------------------------------------------
# 10. Legacy GID fallback
# ---------------------------------------------------------------------------

class TestLegacyGidFallback(TestCase):
    def test_gid_row_updated_when_no_numeric_row(self):
        """
        If a ProductSnapshot was written with a GID-format ID before Task 1
        normalization, the service should still update it.
        """
        shop = make_shop()
        customer = make_customer(shop)
        # Legacy row: GID format
        snap = make_product(shop, "gid://shopify/Product/777")
        # Order line item: numeric ID (as Task 1 normalisation produces)
        make_order(customer, "ORD-1", [
            {"id": "777", "price": "12.00", "quantity": 2}
        ])

        ProductSalesMetricsService.recompute_for_shop(shop)

        snap.refresh_from_db()
        self.assertEqual(snap.purchase_count, 2)
        self.assertEqual(snap.revenue, Decimal("24.00"))

    def test_numeric_row_preferred_over_gid_row(self):
        """
        If both a numeric row and a legacy GID row exist for the same product,
        the numeric row is updated and the GID row stays at zero.
        """
        shop = make_shop()
        customer = make_customer(shop)
        # Two rows for the same product
        gid_snap = make_product(shop, "gid://shopify/Product/888")
        numeric_snap = make_product(shop, "888")
        make_order(customer, "ORD-1", [
            {"id": "888", "price": "5.00", "quantity": 4}
        ])

        ProductSalesMetricsService.recompute_for_shop(shop)

        numeric_snap.refresh_from_db()
        gid_snap.refresh_from_db()
        # Numeric row gets the metrics
        self.assertEqual(numeric_snap.purchase_count, 4)
        self.assertEqual(numeric_snap.revenue, Decimal("20.00"))
        # GID row stays zero
        self.assertEqual(gid_snap.purchase_count, 0)
        self.assertEqual(gid_snap.revenue, Decimal("0"))

    def test_gid_line_item_matches_numeric_snapshot(self):
        """
        If order line item product ID is still a GID, it should be normalised
        and match the numeric ProductSnapshot row.
        """
        shop = make_shop()
        customer = make_customer(shop)
        snap = make_product(shop, "999")
        make_order(customer, "ORD-1", [
            {"id": "gid://shopify/Product/999", "price": "3.00", "quantity": 5}
        ])

        ProductSalesMetricsService.recompute_for_shop(shop)

        snap.refresh_from_db()
        self.assertEqual(snap.purchase_count, 5)
        self.assertEqual(snap.revenue, Decimal("15.00"))


# ---------------------------------------------------------------------------
# 11. Cross-shop isolation
# ---------------------------------------------------------------------------

class TestCrossShopIsolation(TestCase):
    def test_recompute_does_not_affect_other_shop(self):
        shop_a = make_shop("a.myshopify.com")
        shop_b = make_shop("b.myshopify.com")
        customer_a = make_customer(shop_a, "A1")
        customer_b = make_customer(shop_b, "B1")

        # Both shops have a product with the same numeric ID
        snap_a = make_product(shop_a, "CROSS")
        snap_b = make_product(shop_b, "CROSS")

        # Seed shop_b with stale metrics
        ProductSnapshot.objects.filter(pk=snap_b.pk).update(
            revenue=Decimal("500.00"), purchase_count=50
        )

        # Only shop_a has valid orders
        make_order(customer_a, "ORD-A", [
            {"id": "CROSS", "price": "10.00", "quantity": 3}
        ])

        # Recompute only for shop_a
        ProductSalesMetricsService.recompute_for_shop(shop_a)

        snap_a.refresh_from_db()
        snap_b.refresh_from_db()

        # shop_a gets correct values
        self.assertEqual(snap_a.purchase_count, 3)
        self.assertEqual(snap_a.revenue, Decimal("30.00"))
        # shop_b untouched (not reset, not overwritten)
        self.assertEqual(snap_b.purchase_count, 50)
        self.assertEqual(snap_b.revenue, Decimal("500.00"))


# ---------------------------------------------------------------------------
# 12. sync_shop_orders calls recompute_for_shop
# ---------------------------------------------------------------------------

class TestSyncShopOrdersCallsRecompute(TestCase):
    """
    Verify that sync_shop_orders triggers ProductSalesMetricsService.recompute_for_shop
    after successful order processing without hitting the Shopify network.
    """

    @patch("store.tasks.sync_tasks.ProductSalesMetricsService.recompute_for_shop")
    @patch("store.tasks.sync_tasks.CustomerBehaviorService")
    @patch("store.tasks.sync_tasks.ShopifyAPIService")
    def test_recompute_called_once_after_order_sync(
        self, MockAPIService, MockBehaviorService, mock_recompute
    ):
        shop = make_shop("hook-test.myshopify.com")

        # Stub the API to return one fake order, no pagination
        mock_api_instance = MagicMock()
        mock_api_instance.use_graphql = True
        mock_api_instance.get_orders_graphql_paginated.return_value = [
            {
                "id": "5001",
                "test": False,
                "customer": {"id": "C1"},
                "totalPrice": "10.00",
                "lineItems": [],
                "discountCodes": [],
                "cancelledAt": None,
                "financialStatus": "PAID",
                "displayFulfillmentStatus": "FULFILLED",
                "processedAt": "2025-01-01T00:00:00Z",
                "name": "#5001",
                "totalDiscounts": "0",
                "currency": "USD",
            }
        ]
        MockAPIService.return_value = mock_api_instance

        mock_recompute.return_value = {
            "orders_scanned": 1,
            "products_seen": 0,
            "products_updated": 0,
            "products_missing_snapshot": 0,
            "total_revenue": 0.0,
            "total_units": 0,
        }

        from store.tasks.sync_tasks import sync_shop_orders
        sync_shop_orders(shop.id)

        mock_recompute.assert_called_once_with(shop)

    @patch("store.tasks.sync_tasks.ProductSalesMetricsService.recompute_for_shop")
    @patch("store.tasks.sync_tasks.ShopifyAPIService")
    def test_recompute_not_called_on_api_exception(
        self, MockAPIService, mock_recompute
    ):
        """If the API call fails before order processing, recompute should not run."""
        shop = make_shop("fail-test.myshopify.com")

        mock_api_instance = MagicMock()
        mock_api_instance.use_graphql = True
        mock_api_instance.get_orders_graphql_paginated.side_effect = Exception("Network error")
        MockAPIService.return_value = mock_api_instance

        from store.tasks.sync_tasks import sync_shop_orders
        # sync_shop_orders catches and re-raises; max_retries reached raises MaxRetriesExceededError
        try:
            sync_shop_orders(shop.id)
        except Exception:
            pass

        mock_recompute.assert_not_called()


# ---------------------------------------------------------------------------
# Summary stat fields in return dict
# ---------------------------------------------------------------------------

class TestSummaryReturnShape(TestCase):
    def test_return_has_all_keys(self):
        shop = make_shop()
        result = ProductSalesMetricsService.recompute_for_shop(shop)
        for key in (
            "orders_scanned", "products_seen", "products_updated",
            "products_missing_snapshot", "total_revenue", "total_units"
        ):
            self.assertIn(key, result, f"Missing key '{key}' in summary")

    def test_empty_shop_returns_zeros(self):
        shop = make_shop()
        result = ProductSalesMetricsService.recompute_for_shop(shop)
        self.assertEqual(result["orders_scanned"], 0)
        self.assertEqual(result["products_seen"], 0)
        self.assertEqual(result["products_updated"], 0)
        self.assertEqual(result["products_missing_snapshot"], 0)
        self.assertAlmostEqual(result["total_revenue"], 0.0)
        self.assertEqual(result["total_units"], 0)
