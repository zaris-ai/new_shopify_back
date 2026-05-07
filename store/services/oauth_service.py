"""
Shopify OAuth service for authentication and token management.
"""

import hmac
import hashlib
import base64
from typing import Dict
from urllib.parse import urlencode
import requests
from django.conf import settings
from django.core.exceptions import ValidationError
import logging

logger = logging.getLogger(__name__)


class ShopifyOAuthService:
    """
    Service for handling Shopify OAuth 2.0 authentication flow.

    Handles:
    - Authorization URL generation
    - OAuth callback verification
    - Access token exchange
    - HMAC verification
    """

    API_VERSION = settings.SHOPIFY_API_VERSION

    @classmethod
    def generate_authorization_url(
        cls, shop_domain: str, redirect_uri: str, state: str = None
    ) -> str:
        """
        Generate Shopify OAuth authorization URL.

        Args:
            shop_domain: The shop's myshopify.com domain
            redirect_uri: OAuth callback URI
            state: Optional state parameter for CSRF protection

        Returns:
            Authorization URL string
        """
        shop_domain = cls.sanitize_shop_domain(shop_domain)

        params = {
            "client_id": settings.SHOPIFY_API_KEY,
            "scope": settings.SHOPIFY_SCOPES,
            "redirect_uri": redirect_uri,
        }

        if state:
            params["state"] = state

        auth_url = f"https://{shop_domain}/admin/oauth/authorize?{urlencode(params)}"
        logger.info(f"Generated authorization URL for shop: {shop_domain}")
        logger.info(f"Generated authorization URL: {auth_url}")

        return auth_url

    @classmethod
    def exchange_code_for_token(cls, shop_domain: str, code: str) -> str:
        """
        Exchange authorization code for access token.

        Args:
            shop_domain: The shop's myshopify.com domain
            code: Authorization code from OAuth callback

        Returns:
            Access token string

        Raises:
            ValidationError: If token exchange fails
        """
        shop_domain = cls.sanitize_shop_domain(shop_domain)

        url = f"https://{shop_domain}/admin/oauth/access_token"
        payload = {
            "client_id": settings.SHOPIFY_API_KEY,
            "client_secret": settings.SHOPIFY_API_SECRET,
            "code": code,
        }

        try:
            response = requests.post(url, json=payload, timeout=10)
            response.raise_for_status()

            data = response.json()
            access_token = data.get("access_token")

            if not access_token:
                raise ValidationError("No access token in response")

            logger.info(f"Successfully exchanged code for token: {shop_domain}")
            return access_token

        except requests.RequestException as e:
            logger.error(f"Failed to exchange code for token: {e}")
            raise ValidationError(f"Token exchange failed: {str(e)}")

    @classmethod
    def verify_hmac(cls, params: Dict[str, str]) -> bool:
        """
        Verify HMAC signature from Shopify.

        Args:
            params: Query parameters from Shopify request

        Returns:
            True if HMAC is valid, False otherwise
        """
        if "hmac" not in params:
            logger.warning("No HMAC in params")
            return False

        # Make a copy to avoid modifying the original
        params_copy = params.copy()
        received_hmac = params_copy.pop("hmac")

        # Create sorted query string (excluding hmac)
        sorted_params = sorted(params_copy.items())
        query_string = "&".join([f"{k}={v}" for k, v in sorted_params])

        # Calculate expected HMAC
        expected_hmac = hmac.new(
            settings.SHOPIFY_API_SECRET.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        logger.info(
            f"HMAC verification - Expected: {expected_hmac}, Received: {received_hmac}"
        )
        logger.info(f"Query string for HMAC: {query_string}")

        is_valid = hmac.compare_digest(received_hmac, expected_hmac)

        if not is_valid:
            logger.warning(f"HMAC verification failed for shop")

        return is_valid

    @classmethod
    def verify_webhook_hmac(cls, data: bytes, hmac_header: str) -> bool:
        """
        Verify HMAC signature for webhook requests.

        Args:
            data: Raw request body bytes
            hmac_header: X-Shopify-Hmac-SHA256 header value

        Returns:
            True if HMAC is valid, False otherwise
        """
        if not hmac_header:
            logger.warning("No HMAC header in webhook request")
            return False

        # Calculate expected HMAC
        expected_hmac = base64.b64encode(
            hmac.new(
                settings.SHOPIFY_API_SECRET.encode("utf-8"), data, hashlib.sha256
            ).digest()
        ).decode()

        is_valid = hmac.compare_digest(hmac_header, expected_hmac)

        if not is_valid:
            logger.warning("Webhook HMAC verification failed")

        return is_valid

    @classmethod
    def generate_webhook_hmac(cls, data: bytes, secret: str = None) -> str:
        """
        Generate HMAC signature for webhook testing.

        Args:
            data: Raw request body bytes
            secret: Webhook secret (defaults to SHOPIFY_API_SECRET)

        Returns:
            Base64 encoded HMAC signature
        """
        import base64
        import hmac
        import hashlib
        from django.conf import settings

        secret = secret or settings.SHOPIFY_API_SECRET
        return base64.b64encode(
            hmac.new(secret.encode("utf-8"), data, hashlib.sha256).digest()
        ).decode()

    @classmethod
    def sanitize_shop_domain(cls, shop_domain: str) -> str:
        """
        Sanitize and validate shop domain.

        Args:
            shop_domain: Shop domain (may or may not include .myshopify.com)

        Returns:
            Sanitized shop domain with .myshopify.com

        Raises:
            ValidationError: If domain is invalid
        """
        if not shop_domain:
            raise ValidationError("Shop domain is required")

        # Remove protocol if present
        shop_domain = shop_domain.replace("https://", "").replace("http://", "")

        # Remove trailing slash
        shop_domain = shop_domain.rstrip("/")

        # Add .myshopify.com if not present
        if not shop_domain.endswith(".myshopify.com"):
            shop_domain = f"{shop_domain}.myshopify.com"

        # Basic validation
        if not cls.is_valid_shop_domain(shop_domain):
            raise ValidationError(f"Invalid shop domain: {shop_domain}")

        return shop_domain

    @staticmethod
    def is_valid_shop_domain(domain: str) -> bool:
        """
        Validate shop domain format.

        Args:
            domain: Shop domain to validate

        Returns:
            True if valid, False otherwise
        """
        if not domain:
            return False

        # Must end with .myshopify.com
        if not domain.endswith(".myshopify.com"):
            return False

        # Extract shop name
        shop_name = domain.replace(".myshopify.com", "")

        # Shop name must be alphanumeric with hyphens
        if not shop_name or not all(c.isalnum() or c == "-" for c in shop_name):
            return False

        return True

    @classmethod
    def get_shop_info(cls, shop_domain: str, access_token: str) -> Dict:
        """
        Fetch shop information from Shopify API.

        Args:
            shop_domain: Shop domain
            access_token: OAuth access token

        Returns:
            Shop information dict

        Raises:
            ValidationError: If API request fails
        """
        shop_domain = cls.sanitize_shop_domain(shop_domain)
        url = f"https://{shop_domain}/admin/api/{cls.API_VERSION}/shop.json"

        headers = {
            "X-Shopify-Access-Token": access_token,
            "Content-Type": "application/json",
        }

        try:
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()

            data = response.json()
            return data.get("shop", {})

        except requests.RequestException as e:
            logger.error(f"Failed to fetch shop info: {e}")
            raise ValidationError("Failed to fetch shop information")

    @classmethod
    def register_webhooks(
        cls, shop_domain: str, access_token: str, app_url: str
    ) -> Dict:
        """
        Register webhooks with Shopify for real-time event tracking.

        Args:
            shop_domain: Shop domain
            access_token: OAuth access token
            app_url: Your app's base URL for webhook endpoints

        Returns:
            Dict with webhook registration results
        """
        shop_domain = cls.sanitize_shop_domain(shop_domain)

        # Define webhooks to register
        webhooks_to_register = [
            {
                "webhook": {
                    "topic": "orders/create",
                    "address": f"{app_url}/webhooks/orders-create/",
                    "format": "json",
                }
            },
            {
                "webhook": {
                    "topic": "orders/updated",
                    "address": f"{app_url}/webhooks/orders-updated/",
                    "format": "json",
                }
            },
            {
                "webhook": {
                    "topic": "products/update",
                    "address": f"{app_url}/webhooks/products-update/",
                    "format": "json",
                }
            },
            {
                "webhook": {
                    "topic": "app/uninstalled",
                    "address": f"{app_url}/webhooks/app-uninstalled/",
                    "format": "json",
                }
            },
        ]

        headers = {
            "X-Shopify-Access-Token": access_token,
            "Content-Type": "application/json",
        }

        results = {"success": [], "failed": []}

        for webhook_data in webhooks_to_register:
            try:
                url = f"https://{shop_domain}/admin/api/{cls.API_VERSION}/webhooks.json"
                response = requests.post(
                    url, json=webhook_data, headers=headers, timeout=10
                )

                if response.status_code == 201:
                    webhook_info = response.json().get("webhook", {})
                    results["success"].append(
                        {
                            "topic": webhook_info.get("topic"),
                            "id": webhook_info.get("id"),
                            "address": webhook_info.get("address"),
                        }
                    )
                    logger.info(f"Registered webhook: {webhook_info.get('topic')}")
                else:
                    error_msg = f"Failed to register {webhook_data['webhook']['topic']}: {response.text}"
                    results["failed"].append(error_msg)
                    logger.error(error_msg)

            except requests.RequestException as e:
                error_msg = f"Error registering {webhook_data['webhook']['topic']}: {e}"
                results["failed"].append(error_msg)
                logger.error(error_msg)

        return results

    @classmethod
    def list_webhooks(cls, shop_domain: str, access_token: str) -> list:
        """
        List existing webhooks for a shop.

        Args:
            shop_domain: Shop domain
            access_token: OAuth access token

        Returns:
            List of existing webhooks
        """
        shop_domain = cls.sanitize_shop_domain(shop_domain)
        url = f"https://{shop_domain}/admin/api/{cls.API_VERSION}/webhooks.json"

        headers = {
            "X-Shopify-Access-Token": access_token,
            "Content-Type": "application/json",
        }

        try:
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()

            data = response.json()
            return data.get("webhooks", [])

        except requests.RequestException as e:
            logger.error(f"Failed to list webhooks: {e}")
            return []
