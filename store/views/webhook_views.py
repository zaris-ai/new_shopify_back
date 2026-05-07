"""
Webhook management views for Shopify app.

Provides endpoints for:
- Listing registered webhooks
- Registering webhooks
- Checking webhook status
"""

import logging
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema

from store.permissions import IsShopActive
from store.services.webhook_service import WebhookRegistrationService, WebhookTopic

logger = logging.getLogger(__name__)


class WebhookStatusView(APIView):
    """
    Get webhook registration status for the shop.
    """
    permission_classes = [IsShopActive]
    
    @extend_schema(
        tags=["Webhooks"],
        summary="Get webhook status",
        description="Get the current webhook registration status for the shop.",
        responses={200: dict},
    )
    def get(self, request):
        """Return webhook registration status."""
        shop = request.user
        
        try:
            webhook_service = WebhookRegistrationService(
                shop_domain=shop.shopify_domain,
                access_token=shop.get_access_token(),
            )
            
            status_info = webhook_service.get_webhook_status()
            
            return Response({
                "shop": shop.shopify_domain,
                "status": status_info,
            })
            
        except Exception as e:
            logger.error(f"Failed to get webhook status: {e}")
            return Response(
                {"error": f"Failed to get webhook status: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class WebhookListView(APIView):
    """
    List all registered webhooks for the shop.
    """
    permission_classes = [IsShopActive]
    
    @extend_schema(
        tags=["Webhooks"],
        summary="List webhooks",
        description="List all registered webhooks for the authenticated shop.",
        responses={200: dict},
    )
    def get(self, request):
        """Return list of registered webhooks."""
        shop = request.user
        
        try:
            webhook_service = WebhookRegistrationService(
                shop_domain=shop.shopify_domain,
                access_token=shop.get_access_token(),
            )
            
            webhooks = webhook_service.list_webhooks()
            
            return Response({
                "shop": shop.shopify_domain,
                "count": len(webhooks),
                "webhooks": [
                    {
                        "id": w.get("id"),
                        "topic": w.get("topic"),
                        "address": w.get("address"),
                        "format": w.get("format"),
                        "created_at": w.get("created_at"),
                        "updated_at": w.get("updated_at"),
                    }
                    for w in webhooks
                ],
            })
            
        except Exception as e:
            logger.error(f"Failed to list webhooks: {e}")
            return Response(
                {"error": f"Failed to list webhooks: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class RegisterWebhooksView(APIView):
    """
    Register webhooks for the shop.
    """
    permission_classes = [IsShopActive]
    
    @extend_schema(
        tags=["Webhooks"],
        summary="Register webhooks",
        description="Register mandatory GDPR and recommended webhooks for the shop.",
        request={
            "application/json": {
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "enum": ["mandatory", "recommended", "all"],
                        "description": "Type of webhooks to register",
                        "default": "all",
                    },
                    "topics": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Specific topics to register (optional)",
                    },
                },
            }
        },
        responses={200: dict},
    )
    def post(self, request):
        """Register webhooks."""
        shop = request.user
        registration_type = request.data.get("type", "all")
        custom_topics = request.data.get("topics")
        
        try:
            webhook_service = WebhookRegistrationService(
                shop_domain=shop.shopify_domain,
                access_token=shop.get_access_token(),
            )
            
            if custom_topics:
                # Register specific topics
                results = webhook_service.register_app_webhooks(custom_topics)
            elif registration_type == "mandatory":
                results = webhook_service.register_mandatory_webhooks()
            elif registration_type == "recommended":
                results = webhook_service.register_app_webhooks(WebhookTopic.RECOMMENDED)
            else:  # all
                results = webhook_service.register_all_webhooks()
            
            # Summarize results
            created = sum(1 for r in results.values() if r.get("status") == "created")
            updated = sum(1 for r in results.values() if r.get("status") == "updated")
            errors = sum(1 for r in results.values() if r.get("status") == "error")
            
            logger.info(
                f"Webhook registration for {shop.shopify_domain}: "
                f"created={created}, updated={updated}, errors={errors}"
            )
            
            return Response({
                "shop": shop.shopify_domain,
                "summary": {
                    "created": created,
                    "updated": updated,
                    "errors": errors,
                },
                "results": results,
            })
            
        except Exception as e:
            logger.error(f"Failed to register webhooks: {e}")
            return Response(
                {"error": f"Failed to register webhooks: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class DeleteWebhookView(APIView):
    """
    Delete a specific webhook.
    """
    permission_classes = [IsShopActive]
    
    @extend_schema(
        tags=["Webhooks"],
        summary="Delete webhook",
        description="Delete a specific webhook by ID.",
        responses={200: dict},
    )
    def delete(self, request, webhook_id):
        """Delete a webhook."""
        shop = request.user
        
        try:
            webhook_service = WebhookRegistrationService(
                shop_domain=shop.shopify_domain,
                access_token=shop.get_access_token(),
            )
            
            webhook_service.delete_webhook(int(webhook_id))
            
            return Response({
                "message": f"Webhook {webhook_id} deleted successfully",
            })
            
        except Exception as e:
            logger.error(f"Failed to delete webhook {webhook_id}: {e}")
            return Response(
                {"error": f"Failed to delete webhook: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
