"""
Custom permissions for Shopify app.
"""

from rest_framework import permissions
from django.conf import settings
import logging

logger = logging.getLogger(__name__)


class IsShopActive(permissions.BasePermission):
    """
    Permission class that checks if the shop is active.
    Works with ShopifyAuthentication which sets request.user to Shop instance.
    In development mode (when DEBUG=True), allows access without authentication.
    """

    def has_permission(self, request, view):
        """
        Check if request.user (Shop) exists and is active.
        In development mode, auto-approve with default shop.
        """
        # Development mode: allow access
        if settings.DEBUG or getattr(settings, 'DEVELOPMENT_MODE', False):
            # Set a default shop for development if not authenticated or anonymous
            if (
                not hasattr(request, "user")
                or request.user is None
                or not hasattr(request.user, "is_active")
                or (hasattr(request.user, "is_anonymous") and request.user.is_anonymous)
            ):
                from store.models import Shop

                try:
                    # Try to get or create a dev shop
                    shop, created = Shop.objects.get_or_create(
                        shopify_domain='dev-shop.myshopify.com',
                        defaults={
                            'access_token': 'dev-access-token-for-local-testing',
                            'is_active': True,
                        }
                    )
                    request.user = shop
                    if created:
                        logger.info("Created development shop: dev-shop.myshopify.com")
                except Exception as e:
                    logger.warning(f"Could not create/get dev shop: {e}")
                    # Still allow access in dev mode
            return True

        # Production: require authenticated shop
        # request.user will be a Shop instance from ShopifyAuthentication
        return (
            hasattr(request, "user")
            and request.user is not None
            and hasattr(request.user, "is_active")
            and request.user.is_active
        )


class IsShopActiveOrReadOnly(permissions.BasePermission):
    """
    Allow read-only access to anyone, but write access only to active shops.
    """

    def has_permission(self, request, view):
        """
        Read permissions are allowed to any request,
        Write permissions only to active shops.
        """
        # Read permissions (GET, HEAD, OPTIONS)
        if request.method in permissions.SAFE_METHODS:
            return True

        # Write permissions require active shop
        return (
            hasattr(request, "user")
            and request.user is not None
            and hasattr(request.user, "is_active")
            and request.user.is_active
        )
