"""
Check which shops have invalid encrypted tokens and need reinstallation.

Usage:
    python manage.py check_shop_tokens
"""

from django.core.management.base import BaseCommand
from store.models import Shop
import logging

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Check which shops have invalid encrypted tokens"

    def handle(self, *args, **options):
        shops = Shop.objects.filter(is_active=True)
        
        self.stdout.write(f"\nChecking {shops.count()} active shop(s)...\n")
        self.stdout.write("=" * 70)
        
        valid_count = 0
        invalid_count = 0
        invalid_shops = []

        for shop in shops:
            try:
                # Try to decrypt token
                shop.get_access_token()
                self.stdout.write(
                    self.style.SUCCESS(f"✓ {shop.shopify_domain} - Token OK")
                )
                valid_count += 1
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f"✗ {shop.shopify_domain} - Token INVALID")
                )
                invalid_count += 1
                invalid_shops.append(shop.shopify_domain)

        self.stdout.write("\n" + "=" * 70)
        self.stdout.write(f"\nSummary:")
        self.stdout.write(self.style.SUCCESS(f"  Valid tokens: {valid_count}"))
        
        if invalid_count > 0:
            self.stdout.write(self.style.ERROR(f"  Invalid tokens: {invalid_count}"))
            self.stdout.write("\n" + "=" * 70)
            self.stdout.write(
                self.style.WARNING("\nShops requiring reinstallation:")
            )
            for domain in invalid_shops:
                reinstall_url = f"https://api.arkaanalyzer.com/api/store/install?shop={domain}"
                self.stdout.write(f"\n  Shop: {domain}")
                self.stdout.write(f"  Reinstall URL: {reinstall_url}")
            
            self.stdout.write("\n" + "=" * 70)
            self.stdout.write(
                self.style.WARNING(
                    "\nIMPORTANT: The SECRET_KEY has changed since these shops were installed."
                )
            )
            self.stdout.write(
                "To fix: Ask the merchant to reinstall the app using the URLs above."
            )
        else:
            self.stdout.write(self.style.SUCCESS("\n  All tokens are valid!"))
        
        self.stdout.write("")
