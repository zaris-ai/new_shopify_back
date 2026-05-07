"""
Tests for the shop-scoped order deduplication fix.

Verifies that the same Shopify order processed through multiple paths
(sync → anonymous, webhook → real customer) results in exactly ONE
row in CustomerPurchaseHistory.
"""

from django.test import TestCase
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal

from store.models import Shop, CustomerProfile, CustomerPurchaseHistory
from store.services.customer_behavior_service import CustomerBehaviorService


class OrderDeduplicationTestCase(TestCase):
    """Test that dual-path order ingestion does NOT create duplicates."""

    def setUp(self):
        self.shop = Shop.objects.create(
            shopify_domain="dedup-test.myshopify.com",
            access_token="tok",
            plan="pro",
            is_active=True,
        )
        self.service = CustomerBehaviorService(self.shop)

    # ── GraphQL path tests ──────────────────────────────────────

    def _make_graphql_order(self, order_id="gid://shopify/Order/111",
                            customer=None, total="50.00"):
        """Build a minimal GraphQL-shaped order dict."""
        return {
            "id": order_id,
            "name": "#1001",
            "totalPrice": total,
            "createdAt": "2026-03-01T12:00:00Z",
            "processedAt": "2026-03-01T12:00:00Z",
            "cancelledAt": None,
            "financialStatus": "PAID",
            "displayFulfillmentStatus": "unfulfilled",
            "totalDiscounts": "0",
            "discountCodes": [],
            "currency": "USD",
            "lineItems": [],
            "customer": customer,
        }

    def test_sync_then_webhook_produces_one_row(self):
        """Sync (anonymous) followed by webhook (real customer) → 1 row."""
        order_id = "gid://shopify/Order/100"

        # 1) Sync path — no customer data
        self.service.process_order_graphql(self._make_graphql_order(
            order_id=order_id, customer=None,
        ))
        self.assertEqual(
            CustomerPurchaseHistory.objects.filter(
                customer__shop=self.shop, shopify_order_id=order_id,
            ).count(),
            1,
        )
        # Should be under __anonymous__
        row = CustomerPurchaseHistory.objects.get(
            customer__shop=self.shop, shopify_order_id=order_id,
        )
        self.assertEqual(row.customer.shopify_customer_id, "__anonymous__")

        # 2) Webhook path — real customer
        self.service.process_order_graphql(self._make_graphql_order(
            order_id=order_id,
            customer={"id": "gid://shopify/Customer/999", "email": "a@b.com",
                       "firstName": "Alice", "lastName": "B"},
        ))
        # Still only 1 row
        self.assertEqual(
            CustomerPurchaseHistory.objects.filter(
                customer__shop=self.shop, shopify_order_id=order_id,
            ).count(),
            1,
        )
        # Now attached to the real customer
        row.refresh_from_db()
        self.assertEqual(row.customer.shopify_customer_id,
                         "gid://shopify/Customer/999")

    def test_webhook_then_sync_keeps_real_customer(self):
        """Webhook (real customer) followed by sync (anonymous) → keeps real."""
        order_id = "gid://shopify/Order/200"

        # 1) Webhook first — real customer
        self.service.process_order_graphql(self._make_graphql_order(
            order_id=order_id,
            customer={"id": "gid://shopify/Customer/888", "email": "b@c.com",
                       "firstName": "Bob", "lastName": "C"},
        ))

        # 2) Sync — anonymous
        self.service.process_order_graphql(self._make_graphql_order(
            order_id=order_id, customer=None,
        ))

        # Still 1 row, still under real customer
        self.assertEqual(
            CustomerPurchaseHistory.objects.filter(
                customer__shop=self.shop, shopify_order_id=order_id,
            ).count(),
            1,
        )
        row = CustomerPurchaseHistory.objects.get(
            customer__shop=self.shop, shopify_order_id=order_id,
        )
        self.assertEqual(row.customer.shopify_customer_id,
                         "gid://shopify/Customer/888")

    def test_same_path_twice_no_duplicate(self):
        """Processing the same order twice on the same path → 1 row."""
        order_id = "gid://shopify/Order/300"
        order = self._make_graphql_order(order_id=order_id, customer=None)

        self.service.process_order_graphql(order)
        self.service.process_order_graphql(order)

        self.assertEqual(
            CustomerPurchaseHistory.objects.filter(
                customer__shop=self.shop, shopify_order_id=order_id,
            ).count(),
            1,
        )

    def test_different_orders_are_not_collapsed(self):
        """Two genuinely different orders stay as two rows."""
        self.service.process_order_graphql(
            self._make_graphql_order(order_id="gid://shopify/Order/400")
        )
        self.service.process_order_graphql(
            self._make_graphql_order(order_id="gid://shopify/Order/401")
        )

        self.assertEqual(
            CustomerPurchaseHistory.objects.filter(
                customer__shop=self.shop,
            ).count(),
            2,
        )

    def test_cross_shop_isolation(self):
        """Same Shopify order ID on two different shops → 2 rows (one each)."""
        shop2 = Shop.objects.create(
            shopify_domain="other-shop.myshopify.com",
            access_token="tok2",
            plan="pro",
            is_active=True,
        )
        service2 = CustomerBehaviorService(shop2)
        order_id = "gid://shopify/Order/500"

        self.service.process_order_graphql(
            self._make_graphql_order(order_id=order_id)
        )
        service2.process_order_graphql(
            self._make_graphql_order(order_id=order_id)
        )

        # Each shop has exactly 1 row
        self.assertEqual(
            CustomerPurchaseHistory.objects.filter(
                customer__shop=self.shop, shopify_order_id=order_id,
            ).count(),
            1,
        )
        self.assertEqual(
            CustomerPurchaseHistory.objects.filter(
                customer__shop=shop2, shopify_order_id=order_id,
            ).count(),
            1,
        )

    # ── REST path tests ─────────────────────────────────────────

    def _make_rest_order(self, order_id=111, customer=None, total="50.00"):
        """Build a minimal REST-shaped order dict."""
        return {
            "id": order_id,
            "name": "#1001",
            "total_price": total,
            "created_at": "2026-03-01T12:00:00Z",
            "cancelled_at": None,
            "financial_status": "paid",
            "fulfillment_status": None,
            "total_discounts": "0",
            "discount_codes": [],
            "currency": "USD",
            "line_items": [],
            "customer": customer,
        }

    def test_rest_sync_then_webhook_produces_one_row(self):
        """REST path: anonymous then real customer → 1 row."""
        order_id = 600

        self.service.process_order(self._make_rest_order(order_id=order_id))
        self.service.process_order(self._make_rest_order(
            order_id=order_id,
            customer={"id": 777, "email": "x@y.com",
                       "first_name": "X", "last_name": "Y"},
        ))

        self.assertEqual(
            CustomerPurchaseHistory.objects.filter(
                customer__shop=self.shop, shopify_order_id=str(order_id),
            ).count(),
            1,
        )

    def test_order_total_updates_on_second_process(self):
        """Re-processing with a new total updates the existing row."""
        order_id = "gid://shopify/Order/700"

        self.service.process_order_graphql(
            self._make_graphql_order(order_id=order_id, total="50.00")
        )
        self.service.process_order_graphql(
            self._make_graphql_order(order_id=order_id, total="75.00")
        )

        row = CustomerPurchaseHistory.objects.get(
            customer__shop=self.shop, shopify_order_id=order_id,
        )
        self.assertEqual(row.order_total, Decimal("75.00"))
