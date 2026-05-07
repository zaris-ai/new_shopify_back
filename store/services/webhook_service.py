"""
Shopify Webhook Registration Service.

Handles automatic registration and management of Shopify webhooks.

NOTE: GDPR webhooks (customers/data_request, customers/redact, shop/redact)
CANNOT be registered via REST API. They must be configured manually in the
Shopify Partner Dashboard under App Setup > Compliance webhooks.

Reference: https://shopify.dev/docs/apps/webhooks
"""

import logging
from typing import Dict, List, Optional
from django.conf import settings
import requests

logger = logging.getLogger(__name__)


class WebhookTopic:
    """Webhook topics supported by the app."""
    
    # App lifecycle
    APP_UNINSTALLED = "app/uninstalled"
    
    # Product events
    PRODUCTS_CREATE = "products/create"
    PRODUCTS_UPDATE = "products/update"
    PRODUCTS_DELETE = "products/delete"
    
    # Order events
    ORDERS_CREATE = "orders/create"
    ORDERS_UPDATED = "orders/updated"
    
    # Webhooks that CAN be registered via REST API
    RECOMMENDED = [
        APP_UNINSTALLED,
        PRODUCTS_CREATE,
        PRODUCTS_UPDATE,
        PRODUCTS_DELETE,
        ORDERS_CREATE,
        ORDERS_UPDATED,
    ]
    
    # GDPR webhooks - these are for REFERENCE ONLY
    # They CANNOT be registered via API and will return 404 if you try
    # Configure these in Shopify Partner Dashboard only:
    GDPR_WEBHOOKS_INFO = [
        "customers/data_request",  # Customer requests their data
        "customers/redact",        # Customer requests data deletion
        "shop/redact",             # Shop requests all data deletion
    ]


class WebhookRegistrationService:
    """
    Service for registering and managing Shopify webhooks.
    
    NOTE: GDPR webhooks cannot be registered via this service.
    They must be configured in Shopify Partner Dashboard.
    """
    
    API_VERSION = settings.SHOPIFY_API_VERSION
    
    def __init__(self, shop_domain: str, access_token: str):
        """
        Initialize webhook service.
        
        Args:
            shop_domain: The shop's myshopify.com domain
            access_token: Shop's access token
        """
        self.shop_domain = shop_domain
        self.access_token = access_token
        self.base_url = f"https://{shop_domain}/admin/api/{self.API_VERSION}"
        self.headers = {
            "X-Shopify-Access-Token": access_token,
            "Content-Type": "application/json",
        }
        self.webhook_base_url = getattr(
            settings, "BACKEND_URL", "http://localhost:8000"
        )
    
    def get_webhook_endpoint(self, topic: str) -> str:
        """
        Get the webhook endpoint URL for a topic.
        
        Args:
            topic: The webhook topic
            
        Returns:
            Full URL for the webhook endpoint
        """
        endpoint_path = topic.replace("/", "-").replace("_", "-")
        return f"{self.webhook_base_url}/api/webhooks/{endpoint_path}/"
    
    def list_webhooks(self) -> List[Dict]:
        """
        List all registered webhooks for the shop.
        
        Returns:
            List of webhook dictionaries
        """
        try:
            response = requests.get(
                f"{self.base_url}/webhooks.json",
                headers=self.headers,
                timeout=10,
            )
            response.raise_for_status()
            return response.json().get("webhooks", [])
        except requests.RequestException as e:
            logger.error(f"Failed to list webhooks: {e}")
            raise
    
    def get_webhook(self, webhook_id: int) -> Optional[Dict]:
        """Get a specific webhook by ID."""
        try:
            response = requests.get(
                f"{self.base_url}/webhooks/{webhook_id}.json",
                headers=self.headers,
                timeout=10,
            )
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json().get("webhook")
        except requests.RequestException as e:
            logger.error(f"Failed to get webhook {webhook_id}: {e}")
            raise
    
    def create_webhook(self, topic: str, address: str = None) -> Dict:
        """
        Create a new webhook subscription.
        
        Args:
            topic: Webhook topic (e.g., 'orders/create')
            address: Webhook endpoint URL (defaults to auto-generated)
            
        Returns:
            Created webhook dict
        """
        if address is None:
            address = self.get_webhook_endpoint(topic)
        
        payload = {
            "webhook": {
                "topic": topic,
                "address": address,
                "format": "json",
            }
        }
        
        try:
            response = requests.post(
                f"{self.base_url}/webhooks.json",
                headers=self.headers,
                json=payload,
                timeout=10,
            )
            response.raise_for_status()
            webhook = response.json().get("webhook", {})
            logger.info(
                f"Created webhook for {self.shop_domain}: "
                f"topic={topic}, id={webhook.get('id')}"
            )
            return webhook
        except requests.RequestException as e:
            logger.error(f"Failed to create webhook for {topic}: {e}")
            raise
    
    def update_webhook(self, webhook_id: int, address: str) -> Dict:
        """Update an existing webhook."""
        payload = {"webhook": {"id": webhook_id, "address": address}}
        
        try:
            response = requests.put(
                f"{self.base_url}/webhooks/{webhook_id}.json",
                headers=self.headers,
                json=payload,
                timeout=10,
            )
            response.raise_for_status()
            return response.json().get("webhook", {})
        except requests.RequestException as e:
            logger.error(f"Failed to update webhook {webhook_id}: {e}")
            raise
    
    def delete_webhook(self, webhook_id: int) -> bool:
        """Delete a webhook."""
        try:
            response = requests.delete(
                f"{self.base_url}/webhooks/{webhook_id}.json",
                headers=self.headers,
                timeout=10,
            )
            response.raise_for_status()
            logger.info(f"Deleted webhook {webhook_id} for {self.shop_domain}")
            return True
        except requests.RequestException as e:
            logger.error(f"Failed to delete webhook {webhook_id}: {e}")
            raise
    
    def register_app_webhooks(self, topics: List[str] = None) -> Dict[str, Dict]:
        """
        Register app-specific webhooks (NOT GDPR).
        
        Args:
            topics: List of topics to register (defaults to RECOMMENDED)
            
        Returns:
            Dict mapping topic to webhook info
        """
        if topics is None:
            topics = WebhookTopic.RECOMMENDED
        
        results = {}
        existing = self.list_webhooks()
        existing_topics = {w["topic"]: w for w in existing}
        
        for topic in topics:
            try:
                if topic in existing_topics:
                    webhook_id = existing_topics[topic]["id"]
                    address = self.get_webhook_endpoint(topic)
                    webhook = self.update_webhook(webhook_id, address)
                    results[topic] = {"status": "updated", "webhook": webhook}
                else:
                    webhook = self.create_webhook(topic)
                    results[topic] = {"status": "created", "webhook": webhook}
            except Exception as e:
                results[topic] = {"status": "error", "error": str(e)}
                logger.error(f"Failed to register {topic}: {e}")
        
        return results
    
    def register_all_webhooks(self) -> Dict[str, Dict]:
        """
        Register all recommended webhooks.
        
        NOTE: GDPR webhooks are NOT included - they must be
        configured in Shopify Partner Dashboard manually.
        
        Returns:
            Dict mapping topic to webhook info
        """
        return self.register_app_webhooks(WebhookTopic.RECOMMENDED)
    
    def get_webhook_status(self) -> Dict:
        """
        Get overall webhook registration status.
        
        Returns:
            Dict with status summary
        """
        existing = self.list_webhooks()
        existing_topics = {w["topic"] for w in existing}
        
        return {
            "total_webhooks": len(existing),
            "registered_webhooks": {
                topic: topic in existing_topics
                for topic in WebhookTopic.RECOMMENDED
            },
            "all_topics": list(existing_topics),
            "note": "GDPR webhooks must be configured in Partner Dashboard",
        }
