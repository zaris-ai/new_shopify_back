"""
Management command to rebuild ProductSnapshot analytics from real order data.

This command:
1. Normalizes shopify_product_id from GraphQL GID format to numeric
   (e.g. "gid://shopify/Product/123" → "123") so that IDs match
   between product sync and order line-item updates.
2. Recomputes purchase_count and revenue on every ProductSnapshot
   from the persisted CustomerPurchaseHistory records.

Safe to re-run: it replaces (not increments) analytics fields.

Usage:
    # Rebuild ALL active shops
    python manage.py rebuild_product_snapshots

    # Rebuild a single shop
    python manage.py rebuild_product_snapshots --shop-domain mystore.myshopify.com

    # Dry-run: show what would change without writing
    python manage.py rebuild_product_snapshots --dry-run
"""

from collections import defaultdict
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from store.models import Shop, ProductSnapshot, CustomerPurchaseHistory


class Command(BaseCommand):
    help = (
        "Normalize product IDs and rebuild ProductSnapshot purchase_count/revenue "
        "from persisted order history."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--shop-domain",
            type=str,
            default=None,
            help="Only rebuild snapshots for this shop domain.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would change without writing to DB.",
        )

    def handle(self, *args, **options):
        domain = options["shop_domain"]
        dry_run = options["dry_run"]

        shops = Shop.objects.filter(is_active=True)
        if domain:
            shops = shops.filter(shopify_domain=domain)
            if not shops.exists():
                raise CommandError(f"No active shop found for domain: {domain}")

        for shop in shops:
            self.stdout.write(f"\n{'='*60}")
            self.stdout.write(f"Shop: {shop.shopify_domain}")
            self.stdout.write(f"{'='*60}")

            self._normalize_product_ids(shop, dry_run)
            self._rebuild_snapshot_metrics(shop, dry_run)

        self.stdout.write(self.style.SUCCESS("\nDone."))

    # ------------------------------------------------------------------
    # Step 1: Normalize GID → numeric for shopify_product_id
    # ------------------------------------------------------------------
    def _normalize_product_ids(self, shop, dry_run):
        """
        Convert any shopify_product_id that is in GID format
        ("gid://shopify/Product/123") to plain numeric ("123").
        """
        gid_snapshots = ProductSnapshot.objects.filter(
            shop=shop,
            shopify_product_id__startswith="gid://",
        )
        count = gid_snapshots.count()
        if count == 0:
            self.stdout.write("  Product IDs: all already numeric ✓")
            return

        self.stdout.write(
            f"  Product IDs: {count} snapshot(s) with GID format — normalizing..."
        )

        for snap in gid_snapshots:
            old_id = snap.shopify_product_id
            new_id = old_id.split("/")[-1]  # extract numeric part

            # Check if a snapshot with the numeric ID already exists
            existing = ProductSnapshot.objects.filter(
                shop=shop, shopify_product_id=new_id
            ).exclude(pk=snap.pk).first()

            if existing:
                # Merge: keep the existing numeric-ID row, delete the GID row
                self.stdout.write(
                    f"    {old_id} → {new_id} (merge: keeping existing row pk={existing.pk}, "
                    f"deleting duplicate pk={snap.pk})"
                )
                if not dry_run:
                    snap.delete()
            else:
                self.stdout.write(f"    {old_id} → {new_id}")
                if not dry_run:
                    snap.shopify_product_id = new_id
                    snap.save(update_fields=["shopify_product_id"])

        if dry_run:
            self.stdout.write(self.style.WARNING("    [DRY RUN] No changes written."))

    # ------------------------------------------------------------------
    # Step 2: Rebuild purchase_count and revenue from order history
    # ------------------------------------------------------------------
    def _rebuild_snapshot_metrics(self, shop, dry_run):
        """
        Recompute purchase_count and revenue for every ProductSnapshot
        by scanning CustomerPurchaseHistory.products_purchased JSON.
        """
        # Aggregate totals per product_id from all non-cancelled, non-refunded orders
        orders = CustomerPurchaseHistory.objects.filter(
            customer__shop=shop,
            is_cancelled=False,
            is_refunded=False,
        )

        # product_id → {units: int, revenue: Decimal}
        product_totals = defaultdict(lambda: {"units": 0, "revenue": Decimal("0")})

        order_count = 0
        for order in orders.iterator():
            order_count += 1
            for item in order.products_purchased:
                raw_id = str(item.get("id", ""))
                # Normalize: strip GID prefix if present
                if raw_id.startswith("gid://"):
                    product_id = raw_id.split("/")[-1]
                else:
                    product_id = raw_id

                if not product_id:
                    continue

                quantity = int(item.get("quantity", 1))
                price = Decimal(str(item.get("price", "0")))
                line_revenue = price * quantity

                product_totals[product_id]["units"] += quantity
                product_totals[product_id]["revenue"] += line_revenue

        self.stdout.write(
            f"  Orders scanned: {order_count}, "
            f"products with sales: {len(product_totals)}"
        )

        # Apply to ProductSnapshot rows
        snapshots = ProductSnapshot.objects.filter(shop=shop)
        updated = 0
        zeroed = 0

        with transaction.atomic():
            for snap in snapshots:
                pid = snap.shopify_product_id
                totals = product_totals.get(pid)

                if totals:
                    new_count = totals["units"]
                    new_revenue = totals["revenue"]
                else:
                    new_count = 0
                    new_revenue = Decimal("0")

                changed = (
                    snap.purchase_count != new_count
                    or snap.revenue != new_revenue
                )

                if changed:
                    if totals:
                        self.stdout.write(
                            f"    {snap.title} (id={pid}): "
                            f"purchase_count {snap.purchase_count} → {new_count}, "
                            f"revenue ${snap.revenue} → ${new_revenue}"
                        )
                        updated += 1
                    else:
                        zeroed += 1

                    if not dry_run:
                        snap.purchase_count = new_count
                        snap.revenue = new_revenue
                        snap.save(update_fields=["purchase_count", "revenue"])

        self.stdout.write(
            f"  Snapshots updated: {updated}, reset to zero: {zeroed}"
        )
        if dry_run:
            self.stdout.write(self.style.WARNING("    [DRY RUN] No changes written."))
