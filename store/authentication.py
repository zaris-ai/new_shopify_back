"""
Custom authentication classes for DRF.

Supports:
1. ShopifySessionTokenAuthentication - For embedded apps using App Bridge (REQUIRED)
2. ShopifyAuthentication - Legacy header-based auth (for webhooks/development)
"""

from rest_framework import authentication
from rest_framework import exceptions
from django.conf import settings
from .models import Shop
import jwt
import time
import logging

logger = logging.getLogger(__name__)


class ShopifySessionTokenAuthentication(authentication.BaseAuthentication):
    """
    Authenticate requests using Shopify App Bridge session tokens.
    
    This is the REQUIRED authentication method for embedded Shopify apps.
    Session tokens are JWTs issued by App Bridge that contain:
    - iss: Shop admin URL (e.g., https://shop.myshopify.com/admin)
    - dest: Shop URL (e.g., https://shop.myshopify.com)
    - aud: API key of the app
    - sub: User ID who is using the app
    - exp: Expiration timestamp
    - nbf: Not before timestamp
    - iat: Issued at timestamp
    - jti: Unique token ID
    
    Reference: https://shopify.dev/docs/apps/auth/session-tokens
    """
    
    def authenticate(self, request):
        """
        Authenticate using Bearer token from Authorization header.
        
        Returns:
            Tuple of (shop, token_payload) if authenticated
            None if no Bearer token present
            
        Raises:
            AuthenticationFailed if token is invalid
        """
        auth_header = request.META.get("HTTP_AUTHORIZATION", "")
        
        # Log the request for debugging (without exposing full token)
        request_path = request.get_full_path()
        logger.debug(f"🔐 Auth attempt for {request.method} {request_path}")
        
        if not auth_header.startswith("Bearer "):
            # No Bearer token, let other authenticators try
            logger.debug("   No Bearer token in Authorization header")
            return None
        
        token = auth_header[7:]  # Remove "Bearer " prefix
        
        if not token:
            logger.warning("   Empty Bearer token")
            return None
        
        # Log token format (first/last chars only for security)
        token_preview = f"{token[:20]}...{token[-20:]}" if len(token) > 40 else "***"
        logger.debug(f"   Token preview: {token_preview}")
        
        try:
            # Decode and verify the session token
            # Shopify session tokens use HS256 with the API secret
            logger.debug(f"   Decoding JWT with audience: {settings.SHOPIFY_API_KEY}")
            
            payload = jwt.decode(
                token,
                settings.SHOPIFY_API_SECRET,
                algorithms=["HS256"],
                audience=settings.SHOPIFY_API_KEY,
                options={
                    "require": ["exp", "iss", "dest", "aud"],
                    "verify_exp": True,
                    "verify_aud": True,
                }
            )
            
            # Extract shop domain from 'dest' claim
            # dest is like "https://mystore.myshopify.com"
            dest = payload.get("dest", "")
            iss = payload.get("iss", "")
            exp = payload.get("exp", 0)
            
            logger.debug(f"   Token claims: dest={dest}, iss={iss}, exp={exp}")
            
            shop_domain = dest.replace("https://", "").replace("http://", "").rstrip("/")
            
            if not shop_domain:
                logger.warning("❌ Session token missing 'dest' claim")
                raise exceptions.AuthenticationFailed("Invalid session token: missing shop")
            
            # Validate shop domain format
            if not shop_domain.endswith(".myshopify.com"):
                logger.warning(f"❌ Invalid shop domain in session token: {shop_domain}")
                raise exceptions.AuthenticationFailed("Invalid session token: invalid shop domain")
            
            # Get the shop from database
            try:
                shop = Shop.objects.get(shopify_domain=shop_domain, is_active=True)
                logger.info(f"✅ Session token auth successful for {shop_domain} | User: {payload.get('sub', 'unknown')}")
            except Shop.DoesNotExist:
                logger.warning(f"❌ Shop not found for session token: {shop_domain}")
                raise exceptions.AuthenticationFailed("Shop not found or inactive")
            
            return (shop, payload)
            
        except jwt.ExpiredSignatureError as e:
            logger.warning(f"❌ Session token expired: {e}")
            raise exceptions.AuthenticationFailed("Session token expired. Please refresh the page.")
        except jwt.InvalidAudienceError as e:
            logger.warning(f"❌ Session token has invalid audience: {e}")
            logger.warning(f"   Expected: {settings.SHOPIFY_API_KEY}")
            raise exceptions.AuthenticationFailed("Invalid session token: wrong app")
        except jwt.DecodeError as e:
            logger.error(f"❌ Session token decode error: {e}")
            logger.error(f"   Token length: {len(token)}")
            logger.error(f"   Token parts: {len(token.split('.'))}")
            raise exceptions.AuthenticationFailed("Invalid session token: decode error")
        except jwt.InvalidTokenError as e:
            logger.warning(f"❌ Invalid session token: {e}")
            raise exceptions.AuthenticationFailed("Invalid session token")
    
    def authenticate_header(self, request):
        """Return the authentication scheme for 401 responses."""
        return "Bearer"


class ShopifyAuthentication(authentication.BaseAuthentication):
    """
    Custom authentication for Shopify API requests.

    Security changes:
    - Requires `X-Shopify-Shop-Domain` header to identify the shop (no query-param fallback).
    - Requires `X-Shopify-Access-Token` header and verifies it matches the stored
      access token for the shop (unless running in DEBUG where a missing token is allowed).
    """

    def authenticate(self, request):
        """
        Authenticate the request and return a two-tuple of (shop, None).

        Returns None if the authentication headers are not present (so other
        authentication backends or AllowAny views can proceed). Raises
        `AuthenticationFailed` when the headers are present but invalid.
        """
        # Require shop domain header only (do not accept query param for auth)
        shop_domain = request.META.get("HTTP_X_SHOPIFY_SHOP_DOMAIN")

        if not shop_domain:
            # No shop header provided; do not authenticate here
            return None

        try:
            shop = Shop.objects.get(shopify_domain=shop_domain, is_active=True)
        except Shop.DoesNotExist:
            logger.warning(f"Shop not found or inactive: {shop_domain}")
            raise exceptions.AuthenticationFailed("Shop not found or inactive")

        # Require access token header and verify it matches stored token
        provided_token = request.META.get("HTTP_X_SHOPIFY_ACCESS_TOKEN")

        if not provided_token:
            if settings.DEBUG:
                # DEBUG only: allow header-only auth for local development convenience.
                # This path is NEVER reached in production (DEBUG=False).
                logger.debug(
                    "DEBUG mode: no access token header for shop %s; allowing (development only).",
                    shop_domain,
                )
                return (shop, None)
            raise exceptions.AuthenticationFailed(
                "Missing X-Shopify-Access-Token header"
            )

        try:
            real_token = shop.get_access_token()
        except Exception as e:
            logger.error(
                "Failed to decrypt access token for shop %s: %s", shop_domain, e
            )
            raise exceptions.AuthenticationFailed("Server error validating shop token")

        if provided_token != real_token:
            logger.warning("Invalid access token provided for shop %s", shop_domain)
            raise exceptions.AuthenticationFailed("Invalid access token")

        # All checks passed
        return (shop, None)


class OptionalShopifyAuthentication(ShopifyAuthentication):
    """
    Optional Shopify authentication - doesn't raise exception if not authenticated.
    This is useful for endpoints that accept both authenticated shop and anonymous access.
    """

    def authenticate(self, request):
        try:
            return super().authenticate(request)
        except exceptions.AuthenticationFailed:
            return None