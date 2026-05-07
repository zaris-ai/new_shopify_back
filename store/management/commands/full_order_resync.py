"""
Management command to trigger a full order resync for all (or specific) active shops.

Usage:
    # Resync ALL active shops
    python manage.py full_order_resync

    # Resync a single shop
    python manage.py full_order_resync --shop-domain mystore.myshopify.com

    # Dry-run: show which shops would be resynced without changing anything
    python manage.py full_order_resync --dry-run

    # Purge stale purchase records before resyncing
    python manage.py full_order_resync --purge

How it works:
    1. Clears `last_sync_at` for the targeted shop(s) so the next sync fetches
       ALL orders from Shopify (not just incremental updates).
    2. Dispatches a Celery `sync_shop_orders` task per shop.
    3. Optionally purges existing CustomerPurchaseHistory records first
       (use with caution — data will be recreated from Shopify).

This command is safe to re-run because `sync_shop_orders` uses
`update_or_create` for every order.
"""

from django.core.management.base import BaseCommand, CommandError
from store.models import Shop, CustomerPurchaseHistory


class Command(BaseCommand):
    help = "Clear last_sync_at and trigger a full order resync for active shops."

    def add_arguments(self, parser):
        parser.add_argument(
            "--shop-domain",
            type=str,
            default=None,
            help="Resync only the shop with this myshopify.com domain.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Show what would happen without making changes.",
        )
        parser.add_argument(
            "--purge",
            action="store_true",
            help="Delete existing purchase records before resyncing (they will be recreated).",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=250,
            help="Batch size per GraphQL request (default: 250).",
        )

    def handle(self, *args, **options):
        from store.tasks.sync_tasks import sync_shop_orders

        domain = options["shop_domain"]
        dry_run = options["dry_run"]
        purge = options["purge"]
        batch_size = options["batch_size"]

        # Build queryset
        shops = Shop.objects.filter(is_active=True)
        if domain:
            shops = shops.filter(shopify_domain=domain)
            if not shops.exists():
                raise CommandError(f"No active shop found for domain: {domain}")

        shop_count = shops.count()
        if shop_count == 0:
            self.stdout.write(self.style.WARNING("No active shops found."))
            return

        self.stdout.write(
            self.style.NOTICE(f"{'[DRY RUN] ' if dry_run else ''}Targeting {shop_count} active shop(s):")
        )
        for shop in shops:
            last = shop.last_sync_at.isoformat() if shop.last_sync_at else "never"
            orders = CustomerPurchaseHistory.objects.filter(customer__shop=shop).count()
            self.stdout.write(f"  • {shop.shopify_domain}  (last_sync_at={last}, orders={orders})")

        if dry_run:
            self.stdout.write(self.style.SUCCESS("\n[DRY RUN] No changes made."))
            return

        # Confirm if not targeting a single shop
        if shop_count > 1 and not domain:
            confirm = input(f"\nResync ALL {shop_count} shops? [y/N] ").strip().lower()
            if confirm != "y":
                self.stdout.write(self.style.WARNING("Aborted."))
                return

        # Execute
        for shop in shops:
            # Optionally purge existing records
            if purge:
                deleted_count, _ = CustomerPurchaseHistory.objects.filter(
                    customer__shop=shop
                ).delete()
                self.stdout.write(
                    self.style.WARNING(
                        f"  Purged {deleted_count} purchase record(s) for {shop.shopify_domain}"
                    )
                )

            # Clear last_sync_at → forces full fetch (no updated_at filter)
            old_sync = shop.last_sync_at
            shop.last_sync_at = None
            shop.save(update_fields=["last_sync_at"])
            self.stdout.write(
                f"  Cleared last_sync_at for {shop.shopify_domain} "
                f"(was {old_sync.isoformat() if old_sync else 'None'})"
            )

            # Dispatch Celery task
            sync_shop_orders.delay(shop.id, limit=batch_size)
            self.stdout.write(
                self.style.SUCCESS(
                    f"  ✓ Dispatched sync_shop_orders for {shop.shopify_domain}"
                )
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"\nDone. {shop_count} resync task(s) dispatched. "
                "Monitor Celery worker logs for progress."
            )
        )
