"""
Views for data synchronization.
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from store.authentication import ShopifyAuthentication
from store.permissions import IsShopActive
from store.models import Shop
from store.tasks.sync_tasks import sync_shop_data
import logging

logger = logging.getLogger(__name__)


class SyncShopDataView(APIView):
    """
    Trigger data synchronization for the current shop.
    """
    authentication_classes = [ShopifyAuthentication]
    permission_classes = [IsShopActive]

    def post(self, request):
        """
        Trigger sync for the authenticated shop.
        """
        try:
            # Get shop from request.user (set by ShopifyAuthentication)
            shop = request.user
            
            if not shop or not isinstance(shop, Shop):
                return Response(
                    {"error": "Authentication required"},
                    status=status.HTTP_401_UNAUTHORIZED,
                )
            
            shop_id = shop.id

            # Trigger sync task
            # Note: sync task will fail if token cannot be decrypted
            # In that case, app needs to be reinstalled
            sync_shop_data.delay(shop_id)

            logger.info(f"Sync triggered for shop: {shop.shopify_domain}")

            return Response(
                {
                    "message": "Sync started successfully",
                    "shop": shop.shopify_domain,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Error triggering sync: {e}", exc_info=True)
            return Response(
                {"error": "Failed to trigger sync"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
