"""
Shop model - represents a Shopify merchant's store.
"""

from django.db import models
from django.utils import timezone
from cryptography.fernet import Fernet
from django.conf import settings
import base64

from common.models import BaseModel


class Shop(BaseModel):
    """
    Represents a Shopify merchant's store that has installed our app.

    Attributes:
        shopify_domain: The myshopify.com domain
        access_token: Encrypted OAuth access token
        installed_at: Timestamp of app installation
        settings: JSON field for merchant preferences
        plan: Subscription plan (future use)
        last_sync_at: Last time data was synced from Shopify
    """

    shopify_domain = models.CharField(
        max_length=255,
        unique=True,
        db_index=True,
        help_text="Shopify domain (e.g., mystore.myshopify.com)",
    )
    access_token = models.TextField(help_text="Encrypted OAuth access token")
    installed_at = models.DateTimeField(
        auto_now_add=True, help_text="When the app was installed"
    )
    settings = models.JSONField(
        default=dict, blank=True, help_text="Merchant preferences and configuration"
    )
    plan = models.CharField(
        max_length=50, default="free", help_text="Subscription plan"
    )
    last_sync_at = models.DateTimeField(
        null=True, blank=True, help_text="Last data sync timestamp"
    )

    class Meta:
        db_table = "shops"
        verbose_name = "Shop"
        verbose_name_plural = "Shops"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["shopify_domain"]),
            models.Index(fields=["is_active"]),
        ]

    def __str__(self) -> str:
        return self.shopify_domain

    def save(self, *args, **kwargs):
        """Override save to encrypt access token."""
        if self.access_token and not self._is_encrypted(self.access_token):
            self.access_token = self._encrypt_token(self.access_token)
        super().save(*args, **kwargs)

    def get_access_token(self) -> str:
        """
        Get decrypted access token.
        
        Raises:
            ValueError: If token cannot be decrypted (SECRET_KEY mismatch)
        """
        try:
            return self._decrypt_token(self.access_token)
        except Exception as e:
            raise ValueError(
                f"Failed to decrypt access token for shop {self.shopify_domain}. "
                f"This typically means the SECRET_KEY has changed since installation. "
                f"Please reinstall the app at: "
                f"https://api.arkaanalyzer.com/api/store/install?shop={self.shopify_domain}"
            ) from e

    def update_sync_timestamp(self):
        """Update the last sync timestamp."""
        self.last_sync_at = timezone.now()
        self.save(update_fields=["last_sync_at"])

    @staticmethod
    def _get_cipher():
        """Get Fernet cipher for encryption/decryption."""
        key = base64.urlsafe_b64encode(
            settings.SECRET_KEY.encode()[:32].ljust(32, b"0")
        )
        return Fernet(key)

    @staticmethod
    def _encrypt_token(token: str) -> str:
        """Encrypt access token."""
        cipher = Shop._get_cipher()
        return cipher.encrypt(token.encode()).decode()

    @staticmethod
    def _decrypt_token(encrypted_token: str) -> str:
        """Decrypt access token."""
        cipher = Shop._get_cipher()
        return cipher.decrypt(encrypted_token.encode()).decode()

    @staticmethod
    def _is_encrypted(token: str) -> bool:
        """Check if token is already encrypted."""
        try:
            Shop._decrypt_token(token)
            return True
        except Exception:
            return False

    def get_webhook_secret(self) -> str:
        """Get webhook secret for HMAC verification."""
        # For now, use the same secret for all shops
        # In production, each shop could have a unique webhook secret
        return settings.SHOPIFY_API_SECRET
