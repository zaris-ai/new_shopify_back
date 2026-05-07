"""
Product Sales Metrics Service — recomputes ProductSnapshot.revenue and
ProductSnapshot.purchase_count from persisted CustomerPurchaseHistory data.

Design: deterministic recompute (not incremental increment)
=========================================================
Reasons:
  - Order sync uses update_or_create. Running it twice on the same data
    must not double-count revenue.
  - Orders can be cancelled or refunded after initial sync. An incremental
    approach would leave stale positive counts; recompute always reflects
    current valid-order state.
  - Webhooks can be delivered more than once. Recompute absorbs retries
    without corruption.

Source of truth: CustomerPurchaseHistory
Excluded: is_cancelled=True rows, is_refunded=True rows
Idempotency: metrics are reset to zero for the shop before writing totals.

Product ID matching strategy
-----------------------------
Task 1 normalised new ProductSnapshot.shopify_product_id values to numeric
strings. However legacy rows may still contain Shopify GIDs
("gid://shopify/Product/123"). This service:
  1. Prefers numeric ProductSnapshot rows for a given product ID.
  2. Falls back to the GID-format row if no numeric row exists.
  3. Records unmatched line items in the summary (products_missing_snapshot).
A one-time backfill migration to normalise legacy GID rows remains a
follow-up task (see report).
"""

from decimal import Decimal, InvalidOperation
from collections import defaultdict
from typing import Dict

import logging

logger = logging.getLogger(__name__)


class ProductSalesMetricsService:
    """
    Recomputes ProductSnapshot.revenue and ProductSnapshot.purchase_count
    from valid CustomerPurchaseHistory rows for a given shop.
    """

    @staticmethod
    def recompute_for_shop(shop) -> Dict:
        """
        Recompute product sales metrics for all products in *shop*.

        Steps:
          1. Query valid (non-cancelled, non-refunded) CustomerPurchaseHistory
             rows for the shop.
          2. Aggregate revenue and purchase_count per product ID from
             products_purchased line items.
          3. Reset all ProductSnapshot sales metrics for the shop to zero.
          4. Write computed totals to matching ProductSnapshot rows.
          5. Return a summary dict.

        Args:
            shop: Shop instance

        Returns:
            {
                "orders_scanned": int,
                "products_seen": int,       # distinct product IDs in valid orders
                "products_updated": int,    # ProductSnapshot rows written
                "products_missing_snapshot": int,  # IDs with no matching row
                "total_revenue": float,
                "total_units": int,
            }
        """
        from store.models import CustomerPurchaseHistory, ProductSnapshot
        from store.services.shop_graphql_service import ShopifyGraphQLService

        # ── 1. Fetch valid orders ────────────────────────────────────────────
        valid_orders = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop,
            is_cancelled=False,
            is_refunded=False,
        ).only("id", "products_purchased")

        orders_scanned = 0
        # product_id (numeric str) → {"revenue": Decimal, "units": int}
        aggregated: Dict[str, Dict] = defaultdict(lambda: {"revenue": Decimal("0"), "units": 0})

        for order in valid_orders:
            orders_scanned += 1
            line_items = order.products_purchased

            if not isinstance(line_items, list):
                logger.warning(
                    "CustomerPurchaseHistory pk=%s has non-list products_purchased; skipping.",
                    order.pk,
                )
                continue

            for item in line_items:
                if not isinstance(item, dict):
                    continue

                raw_id = item.get("id")
                if not raw_id:
                    continue

                # Normalise GID → numeric string
                product_id = ShopifyGraphQLService.extract_numeric_id(str(raw_id))
                if not product_id:
                    continue

                # Parse price safely
                try:
                    price = Decimal(str(item.get("price", 0) or 0))
                except (InvalidOperation, TypeError, ValueError):
                    logger.debug(
                        "Invalid price '%s' in order pk=%s, product id=%s; skipping item.",
                        item.get("price"),
                        order.pk,
                        product_id,
                    )
                    continue

                # Parse quantity safely
                try:
                    quantity = int(item.get("quantity", 0) or 0)
                except (TypeError, ValueError):
                    logger.debug(
                        "Invalid quantity '%s' in order pk=%s, product id=%s; skipping item.",
                        item.get("quantity"),
                        order.pk,
                        product_id,
                    )
                    continue

                if quantity <= 0:
                    continue

                aggregated[product_id]["revenue"] += price * quantity
                aggregated[product_id]["units"] += quantity

        products_seen = len(aggregated)
        total_revenue = sum(v["revenue"] for v in aggregated.values())
        total_units = sum(v["units"] for v in aggregated.values())

        # ── 2. Reset all sales metrics for the shop ──────────────────────────
        ProductSnapshot.objects.filter(shop=shop).update(revenue=0, purchase_count=0)

        # ── 3. Build a lookup of ProductSnapshot rows for this shop ──────────
        # Keyed by shopify_product_id (may be numeric or legacy GID).
        snapshots = {
            s.shopify_product_id: s
            for s in ProductSnapshot.objects.filter(shop=shop)
        }

        # Build a secondary index: numeric_id → snapshot, preferring numeric rows.
        # If both "123" and "gid://shopify/Product/123" exist, "123" wins.
        numeric_to_snapshot: Dict[str, "ProductSnapshot"] = {}
        for pid, snap in snapshots.items():
            numeric = ShopifyGraphQLService.extract_numeric_id(pid)
            if numeric not in numeric_to_snapshot:
                numeric_to_snapshot[numeric] = snap
            else:
                # Prefer the row whose key is already numeric (no GID prefix)
                existing_is_gid = numeric_to_snapshot[numeric].shopify_product_id.startswith("gid://")
                this_is_gid = snap.shopify_product_id.startswith("gid://")
                if existing_is_gid and not this_is_gid:
                    numeric_to_snapshot[numeric] = snap

        # ── 4. Write computed totals ─────────────────────────────────────────
        products_updated = 0
        products_missing_snapshot = 0

        for product_id, totals in aggregated.items():
            snap = numeric_to_snapshot.get(product_id)
            if snap is None:
                logger.debug(
                    "No ProductSnapshot found for product_id=%s in shop=%s; skipping.",
                    product_id,
                    shop.shopify_domain,
                )
                products_missing_snapshot += 1
                continue

            ProductSnapshot.objects.filter(pk=snap.pk).update(
                revenue=totals["revenue"],
                purchase_count=totals["units"],
            )
            products_updated += 1

        logger.info(
            "Recomputed product sales metrics for shop=%s: "
            "orders_scanned=%d, products_seen=%d, products_updated=%d, "
            "products_missing=%d, total_revenue=%s, total_units=%d",
            shop.shopify_domain,
            orders_scanned,
            products_seen,
            products_updated,
            products_missing_snapshot,
            total_revenue,
            total_units,
        )

        return {
            "orders_scanned": orders_scanned,
            "products_seen": products_seen,
            "products_updated": products_updated,
            "products_missing_snapshot": products_missing_snapshot,
            "total_revenue": float(total_revenue),
            "total_units": total_units,
        }
