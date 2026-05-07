"""
Management command to fix encrypted access tokens.

Usage:
    python manage.py fix_encrypted_tokens

This command will:
1. Attempt to decrypt existing tokens
2. For tokens that fail decryption, prompt for manual entry
3. Re-encrypt all tokens with the current SECRET_KEY
"""

from django.core.management.base import BaseCommand
from store.models import Shop
import logging

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Fix encrypted access tokens for shops"

    def add_arguments(self, parser):
        parser.add_argument(
            "--shop-domain",
            type=str,
            help="Specific shop domain to fix (optional)",
        )
        parser.add_argument(
            "--force-reencrypt",
            action="store_true",
            help="Force re-encryption of all tokens even if they decrypt successfully",
        )

    def handle(self, *args, **options):
        shop_domain = options.get("shop_domain")
        force_reencrypt = options.get("force_reencrypt")

        if shop_domain:
            shops = Shop.objects.filter(shopify_domain=shop_domain)
            if not shops.exists():
                self.stdout.write(
                    self.style.ERROR(f"Shop not found: {shop_domain}")
                )
                return
        else:
            shops = Shop.objects.filter(is_active=True)

        self.stdout.write(
            self.style.SUCCESS(f"Checking {shops.count()} shop(s)...")
        )

        fixed_count = 0
        failed_count = 0

        for shop in shops:
            self.stdout.write(f"\nProcessing shop: {shop.shopify_domain}")

            try:
                # Try to decrypt the current token
                decrypted_token = shop.get_access_token()
                self.stdout.write(
                    self.style.SUCCESS("✓ Token decrypts successfully")
                )

                if force_reencrypt:
                    # Re-encrypt with current SECRET_KEY
                    self.stdout.write("Re-encrypting token...")
                    shop.access_token = decrypted_token
                    shop.save()
                    self.stdout.write(self.style.SUCCESS("✓ Token re-encrypted"))
                    fixed_count += 1

            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f"✗ Failed to decrypt token: {e}")
                )
                self.stdout.write(
                    self.style.WARNING(
                        f"\nThe app needs to be reinstalled for shop: {shop.shopify_domain}"
                    )
                )
                self.stdout.write(
                    f"Installation URL: https://api.arkaanalyzer.com/api/store/install?shop={shop.shopify_domain}"
                )
                failed_count += 1

        self.stdout.write("\n" + "=" * 50)
        self.stdout.write(
            self.style.SUCCESS(f"\nFixed: {fixed_count} shop(s)")
        )
        if failed_count > 0:
            self.stdout.write(
                self.style.ERROR(f"Failed: {failed_count} shop(s) - require reinstallation")
            )
