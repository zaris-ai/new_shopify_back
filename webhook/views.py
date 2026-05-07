"""
Webhook views for handling Shopify webhooks.
Converted to Class-Based Views for better code organization.

Uses GraphQL to fetch complete data when webhooks are received,
similar to the customer_analyze module pattern.
"""

import json
import logging
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from store.services.oauth_service import ShopifyOAuthService
from store.models import Shop
from webhook.graphql_service import WebhookGraphQLService

logger = logging.getLogger(__name__)


@method_decorator(csrf_exempt, name="dispatch")
class WebhookHandlerView(APIView):
    """Handle Shopify webhooks."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, topic):
        # Verify HMAC
        hmac_header = request.META.get("HTTP_X_SHOPIFY_HMAC_SHA256")
        if not ShopifyOAuthService.verify_webhook_hmac(request.body, hmac_header):
            logger.warning(f"Invalid HMAC for webhook: {topic}")
            return Response({"error": "Invalid HMAC"}, status=401)

        shop_domain = request.META.get("HTTP_X_SHOPIFY_SHOP_DOMAIN")
        if not shop_domain:
            logger.warning("No shop domain in webhook")
            return Response({"error": "No shop domain"}, status=400)

        # Strip trailing slash before normalization
        topic = topic.rstrip("/")
        topic_normalized = topic.replace("/", "_").replace("-", "_")

        # Handle app_uninstalled SPECIALLY
        if topic_normalized == "app_uninstalled":
            try:
                shop = Shop.objects.get(shopify_domain=shop_domain)
                try:
                    data = json.loads(request.body.decode("utf-8"))
                except json.JSONDecodeError:
                    data = {}
                self.handle_app_uninstall(shop, data)
                logger.info(f"App uninstalled for shop: {shop_domain}")
            except Shop.DoesNotExist:
                logger.info(f"Uninstall webhook for already-removed shop: {shop_domain}")
            # ALWAYS return 200
            return Response({"status": "ok"})

        # For other webhooks
        try:
            shop = Shop.objects.get(shopify_domain=shop_domain, is_active=True)
        except Shop.DoesNotExist:
            logger.info(f"Webhook ignored for inactive shop: {shop_domain}")
            # RETURN 200, not 404!
            return Response({"status": "ignored"})

        try:
            data = json.loads(request.body.decode("utf-8"))
        except json.JSONDecodeError:
            data = {}

        handler_map = {
            "orders_create": self.handle_order_create,
            "orders_updated": self.handle_order_update,
            "products_update": self.handle_product_update,
            "products_create": self.handle_product_create,
            "products_delete": self.handle_product_delete,
        }

        handler = handler_map.get(topic_normalized)
        if handler:
            try:
                handler(shop, data)
                logger.info(f"Processed webhook: {topic} for shop: {shop_domain}")
            except Exception as e:
                logger.error(f"Error processing webhook {topic}: {e}")
                # Still return 200 to acknowledge receipt
        else:
            logger.warning(f"No handler for webhook topic: {topic}")

        # ALWAYS return 200
        return Response({"status": "ok"})

    def handle_order_create(self, shop: Shop, data: dict):
        """
        Handle orders/create webhook.
        
        Uses GraphQL to fetch complete order data instead of relying on webhook payload.
        Uses webhook payload for customer data since GraphQL doesn't return protected fields.
        Uses update_or_create for idempotent processing (prevents duplicates).
        """
        order_id = str(data.get('id'))
        if not order_id:
            logger.warning("No order ID in webhook data")
            return
        
        try:
            # Initialize GraphQL service
            graphql_service = WebhookGraphQLService(
                shop_domain=shop.shopify_domain,
                access_token=shop.get_access_token()
            )
            
            # Fetch complete order data via GraphQL
            order_data = graphql_service.get_order_by_id(order_id)
            
            if not order_data:
                logger.warning(f"Could not fetch order {order_id} via GraphQL")
                return

            # Skip test orders
            if order_data.get("test", False):
                logger.info(f"Skipping test order {order_id}")
                return
            
            # Inject customer email/name from webhook payload (GraphQL blocks protected fields)
            webhook_customer = data.get("customer")
            if webhook_customer:
                webhook_customer_id = str(webhook_customer.get("id", ""))
                
                if not order_data.get("customer"):
                    order_data["customer"] = {
                        "id": webhook_customer_id,
                    }
                else:
                    graphql_customer_id = order_data["customer"].get("id", "")
                    if graphql_customer_id.startswith("gid://"):
                        order_data["customer"]["id"] = graphql_customer_id.split("/")[-1]
                    elif not graphql_customer_id and webhook_customer_id:
                        order_data["customer"]["id"] = webhook_customer_id
                
                # Always inject protected fields from webhook payload
                order_data["customer"]["email"] = webhook_customer.get("email", "")
                order_data["customer"]["firstName"] = webhook_customer.get("first_name", "")
                order_data["customer"]["lastName"] = webhook_customer.get("last_name", "")
                order_data["customer"]["phone"] = webhook_customer.get("phone", "")
            
            # Process order with complete data (uses update_or_create for idempotency)
            from store.services.customer_behavior_service import CustomerBehaviorService
            CustomerBehaviorService(shop).process_order_graphql(order_data)
            
            logger.info(f"Processed order {order_id} via GraphQL for shop {shop.shopify_domain}")
        except Exception as e:
            logger.error(f"Error processing order {order_id}: {e}")

    def handle_order_update(self, shop: Shop, data: dict):
        """
        Handle orders/updated webhook.
        
        Uses GraphQL to fetch complete order data, then updates the existing
        purchase record to reflect cancellation, refund, or fulfillment changes.
        """
        order_id = str(data.get('id'))
        if not order_id:
            logger.warning("No order ID in webhook data")
            return
        
        try:
            # Initialize GraphQL service
            graphql_service = WebhookGraphQLService(
                shop_domain=shop.shopify_domain,
                access_token=shop.get_access_token()
            )
            
            # Fetch complete order data via GraphQL
            order_data = graphql_service.get_order_by_id(order_id)
            
            if not order_data:
                logger.warning(f"Could not fetch order {order_id} via GraphQL")
                return

            # Skip test orders
            if order_data.get("test", False):
                logger.info(f"Skipping test order update {order_id}")
                return

            # Inject customer data from webhook payload for protected fields
            webhook_customer = data.get("customer")
            if webhook_customer:
                if not order_data.get("customer"):
                    order_data["customer"] = {
                        "id": str(webhook_customer.get("id", "")),
                    }
                order_data["customer"]["email"] = webhook_customer.get("email", "")
                order_data["customer"]["firstName"] = webhook_customer.get("first_name", "")
                order_data["customer"]["lastName"] = webhook_customer.get("last_name", "")

            # Re-process order via the behavior service (update_or_create handles upsert)
            # This will update cancellation/refund flags, financial status, etc.
            from store.services.customer_behavior_service import CustomerBehaviorService
            CustomerBehaviorService(shop).process_order_graphql(order_data)
            
            logger.info(
                f"Order {order_id} updated for shop {shop.shopify_domain}: "
                f"Status={order_data.get('financialStatus')}, "
                f"Total=${order_data.get('totalPrice')}"
            )
            
        except Exception as e:
            logger.error(f"Error processing order update {order_id}: {e}")

    def handle_product_update(self, shop: Shop, data: dict):
        """
        Handle products/update webhook.
        
        Uses GraphQL to fetch complete product data.
        """
        product_id = str(data.get('id'))
        if not product_id:
            logger.warning("No product ID in webhook data")
            return
        
        try:
            # Initialize GraphQL service
            graphql_service = WebhookGraphQLService(
                shop_domain=shop.shopify_domain,
                access_token=shop.get_access_token()  # FIXED: Must decrypt token
            )
            
            # Fetch complete product data via GraphQL
            product_data = graphql_service.get_product_by_id(product_id)
            
            if not product_data:
                logger.warning(f"Could not fetch product {product_id} via GraphQL")
                return
            
            logger.info(
                f"Product {product_id} updated for shop {shop.shopify_domain}: "
                f"{product_data.get('title')} - Status={product_data.get('status')}, "
                f"Variants={len(product_data.get('variants', []))}"
            )
            
            # You can add additional processing here if needed
            # For example, sync product data to your database
            
        except Exception as e:
            logger.error(f"Error processing product update {product_id}: {e}")

    def handle_product_create(self, shop: Shop, data: dict):
        """
        Handle products/create webhook.
        
        Uses GraphQL to fetch complete product data.
        """
        product_id = str(data.get('id'))
        if not product_id:
            logger.warning("No product ID in webhook data")
            return
        
        try:
            # Initialize GraphQL service
            graphql_service = WebhookGraphQLService(
                shop_domain=shop.shopify_domain,
                access_token=shop.get_access_token()  # FIXED: Must decrypt token
            )
            
            # Fetch complete product data via GraphQL
            product_data = graphql_service.get_product_by_id(product_id)
            
            if not product_data:
                logger.warning(f"Could not fetch product {product_id} via GraphQL")
                return
            
            logger.info(
                f"Product {product_id} created for shop {shop.shopify_domain}: "
                f"{product_data.get('title')} - {len(product_data.get('variants', []))} variants"
            )
            
            # You can add additional processing here if needed
            # For example, add product to your database
            
        except Exception as e:
            logger.error(f"Error processing product create {product_id}: {e}")

    def handle_product_delete(self, shop: Shop, data: dict):
        """
        Handle products/delete webhook.
        
        Note: For deletions, we only have the webhook data since the product
        no longer exists in Shopify.
        """
        product_id = str(data.get('id'))
        product_title = data.get('title', 'Unknown')
        
        logger.info(
            f"Product {product_id} deleted for shop {shop.shopify_domain}: {product_title}"
        )
        
        # You can add additional processing here if needed
        # For example, mark product as deleted in your database

    def handle_app_uninstall(self, shop: Shop, data: dict):
        """Handle app/uninstalled webhook."""
        shop.is_active = False
        shop.access_token = ""  # Clear token for security
        shop.last_sync_at = None  # Reset so reinstall triggers a clean full sync
        shop.save()
        logger.info(f"App uninstalled for shop: {shop.shopify_domain}")


@method_decorator(csrf_exempt, name="dispatch")
class GDPRWebhookView(APIView):
    """
    Handle GDPR compliance webhooks from Shopify.
    MANDATORY for App Store submission.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, topic):
        # Verify HMAC
        hmac_header = request.META.get("HTTP_X_SHOPIFY_HMAC_SHA256")
        if not ShopifyOAuthService.verify_webhook_hmac(request.body, hmac_header):
            logger.warning(f"Invalid HMAC for GDPR webhook: {topic}")
            return Response({"error": "Invalid HMAC"}, status=401)

        shop_domain = request.META.get("HTTP_X_SHOPIFY_SHOP_DOMAIN")
        
        try:
            data = json.loads(request.body.decode("utf-8"))
        except json.JSONDecodeError:
            data = {}

        logger.info(f"GDPR webhook received: {topic} for shop: {shop_domain}")

        # Route to handler
        handlers = {
            "customers_data_request": self.handle_data_request,
            "customers_redact": self.handle_customers_redact,
            "shop_redact": self.handle_shop_redact,
        }

        handler = handlers.get(topic)
        if handler:
            try:
                handler(shop_domain, data)
            except Exception as e:
                logger.error(f"Error handling GDPR webhook {topic}: {e}")

        # ALWAYS return 200
        return Response({"status": "ok"})

    def handle_data_request(self, shop_domain: str, data: dict):
        """
        Handle customers/data_request webhook.
        Customer requested export of their data. You have 30 days to comply.
        """
        customer = data.get("customer", {})
        customer_email = customer.get("email")
        customer_id = customer.get("id")
        
        logger.info(
            f"GDPR: Customer data request for shop {shop_domain}, "
            f"customer_id: {customer_id}, email: {customer_email}"
        )
        
        # TODO: Implement actual data export
        # For now, log it. In production, you should:
        # 1. Query all data you have for this customer
        # 2. Email it to the merchant or provide a download link

    def handle_customers_redact(self, shop_domain: str, data: dict):
        """
        Handle customers/redact webhook.
        Customer requested deletion of their data. You have 30 days to comply.
        """
        customer = data.get("customer", {})
        customer_id = customer.get("id")
        customer_email = customer.get("email")
        orders_to_redact = data.get("orders_to_redact", [])
        
        logger.info(
            f"GDPR: Customer redact request for shop {shop_domain}, "
            f"customer_id: {customer_id}, orders: {orders_to_redact}"
        )
        
        # TODO: Delete customer data from your database
        # Example:
        # from store.models import CustomerData
        # CustomerData.objects.filter(
        #     shop__shopify_domain=shop_domain,
        #     shopify_customer_id=customer_id
        # ).delete()

    def handle_shop_redact(self, shop_domain: str, data: dict):
        """
        Handle shop/redact webhook.
        Shop requested deletion of ALL data. Sent 48 hours after app uninstall.
        """
        shop_id = data.get("shop_id")
        
        logger.info(f"GDPR: Shop redact request for {shop_domain}, shop_id: {shop_id}")
        
        # Delete ALL data for this shop
        try:
            shop = Shop.objects.get(shopify_domain=shop_domain)
            # Delete all related data
            # Order.objects.filter(shop=shop).delete()
            # Product.objects.filter(shop=shop).delete()
            # CustomerData.objects.filter(shop=shop).delete()
            shop.delete()
            logger.info(f"GDPR: Deleted all data for shop {shop_domain}")
        except Shop.DoesNotExist:
            logger.info(f"GDPR: Shop {shop_domain} already deleted")
