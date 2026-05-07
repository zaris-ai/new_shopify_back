"""
Django management command to force a full order sync.

Usage:
    python manage.py force_sync_orders
    python manage.py force_sync_orders --shop example.myshopify.com
    python manage.py force_sync_orders --all
"""

from django.core.management.base import BaseCommand
from store.models import Shop
from store.tasks.sync_tasks import sync_shop_orders


class Command(BaseCommand):
    help = "Force a full order sync for a shop, ignoring last_sync_at"

    def add_arguments(self, parser):
        parser.add_argument(
            "--shop",
            type=str,
            help="Shop domain (e.g., example.myshopify.com)",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Sync all active shops",
        )
        parser.add_argument(
            "--async",
            action="store_true",
            dest="run_async",
            help="Run as Celery task (default: run synchronously)",
        )

    def handle(self, *args, **options):
        shop_domain = options.get("shop")
        sync_all = options.get("all")
        run_async = options.get("run_async")

        if sync_all:
            shops = Shop.objects.filter(is_active=True)
            self.stdout.write(f"📦 Syncing {shops.count()} shops...")
            
            for shop in shops:
                self.stdout.write(f"\n🔄 Syncing {shop.shopify_domain}...")
                if run_async:
                    sync_shop_orders.delay(shop.id, force_full=True)
                    self.stdout.write(self.style.SUCCESS(f"   ✅ Queued async"))
                else:
                    sync_shop_orders(shop.id, force_full=True)
                    self.stdout.write(self.style.SUCCESS(f"   ✅ Completed"))
        
        elif shop_domain:
            try:
                shop = Shop.objects.get(shopify_domain=shop_domain, is_active=True)
                self.stdout.write(f"🔄 Force syncing orders for: {shop.shopify_domain}")
                
                if run_async:
                    sync_shop_orders.delay(shop.id, force_full=True)
                    self.stdout.write(self.style.SUCCESS("✅ Task queued"))
                else:
                    sync_shop_orders(shop.id, force_full=True)
                    self.stdout.write(self.style.SUCCESS("✅ Sync completed"))
                    
            except Shop.DoesNotExist:
                self.stdout.write(
                    self.style.ERROR(f"❌ Shop not found: {shop_domain}")
                )
                return
        
        else:
            self.stdout.write(
                self.style.ERROR(
                    "❌ Please specify --shop DOMAIN or --all"
                )
            )
