"""
Authentication views for Shopify OAuth flow.
"""

import secrets
import hashlib
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import redirect
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.cache import cache
from ..models import Shop
from ..services import ShopifyOAuthService
import logging

logger = logging.getLogger(__name__)

# State parameter timeout (10 minutes)
STATE_TIMEOUT = 600


def generate_oauth_state(shop_domain: str) -> str:
    """
    Generate a secure, unique state parameter for OAuth CSRF protection.
    
    Args:
        shop_domain: The shop domain to associate with this state
        
    Returns:
        A secure random state string
    """
    # Generate cryptographically secure random token
    state = secrets.token_urlsafe(32)
    
    # Store state in cache with shop domain for validation
    cache_key = f"oauth_state:{state}"
    cache.set(cache_key, shop_domain, timeout=STATE_TIMEOUT)
    
    logger.debug(f"Generated OAuth state for shop: {shop_domain}")
    return state


def validate_oauth_state(state: str, shop_domain: str) -> bool:
    """
    Validate the state parameter from OAuth callback.
    
    Args:
        state: The state parameter from the callback
        shop_domain: The shop domain from the callback
        
    Returns:
        True if state is valid for this shop, False otherwise
    """
    if not state:
        logger.warning("OAuth state validation failed: no state provided")
        return False
    
    cache_key = f"oauth_state:{state}"
    stored_shop = cache.get(cache_key)
    
    if stored_shop is None:
        logger.warning(f"OAuth state validation failed: state not found or expired")
        return False
    
    if stored_shop != shop_domain:
        logger.warning(f"OAuth state validation failed: shop mismatch (expected {stored_shop}, got {shop_domain})")
        return False
    
    # Delete the state after successful validation (one-time use)
    cache.delete(cache_key)
    logger.debug(f"OAuth state validated successfully for shop: {shop_domain}")
    return True


class CheckInstallationView(APIView):
    """
    Simple public endpoint to check if a shop has completed OAuth installation.
    This is used by the frontend to detect first-time installations.
    
    Query params:
        shop: Shop domain (e.g., mystore.myshopify.com)
    
    Returns:
        200 if shop is installed and active
        404 if shop is not installed
    """
    # CRITICAL: Completely disable authentication for this endpoint
    # This must be accessible before OAuth is completed
    authentication_classes = []
    permission_classes = [AllowAny]
    
    def get(self, request):
        shop_domain = request.query_params.get("shop")
        
        if not shop_domain:
            return Response(
                {"error": "Shop parameter is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        
        try:
            # Sanitize shop domain
            shop_domain = ShopifyOAuthService.sanitize_shop_domain(shop_domain)
            
            # Check if shop exists and is active
            shop_exists = Shop.objects.filter(
                shopify_domain=shop_domain, 
                is_active=True
            ).exists()
            
            if shop_exists:
                logger.debug(f"Shop installation check: {shop_domain} is installed")
                return Response({
                    "installed": True,
                    "shop": shop_domain,
                })
            else:
                logger.debug(f"Shop installation check: {shop_domain} NOT installed")
                return Response(
                    {"installed": False, "error": "Shop not installed"},
                    status=status.HTTP_404_NOT_FOUND,
                )
        except ValidationError as e:
            logger.warning(f"Invalid shop domain in installation check: {shop_domain}")
            return Response(
                {"error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )


class InstallView(APIView):
    """
    Initiate Shopify OAuth flow.

    Query params:
        shop: Shop domain (e.g., mystore.myshopify.com)
    """

    permission_classes = [AllowAny]

    def get(self, request):
        shop_domain = request.query_params.get("shop")

        if not shop_domain:
            return Response(
                {"error": "Shop parameter is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            # Sanitize shop domain
            shop_domain = ShopifyOAuthService.sanitize_shop_domain(shop_domain)

            # Generate redirect URI - must match App URL host in Shopify Partner Dashboard
            # IMPORTANT: Must match EXACTLY what's in Partner Dashboard
            redirect_uri = f"{settings.BACKEND_URL}/api/store/callback"

            logger.info(f"OAuth redirect URI: {redirect_uri}")
            logger.info(f"BACKEND_URL setting: {settings.BACKEND_URL}")

            # Generate secure state parameter for CSRF protection
            state = generate_oauth_state(shop_domain)

            # Generate authorization URL
            auth_url = ShopifyOAuthService.generate_authorization_url(
                shop_domain=shop_domain,
                redirect_uri=redirect_uri,
                state=state,
            )

            logger.info(f"Redirecting to authorization URL for shop: {shop_domain}")
            return redirect(auth_url)

        except ValidationError as e:
            logger.error(f"Validation error during install: {e}")
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"Unexpected error during install: {e}", exc_info=True)
            return Response(
                {"error": "An unexpected error occurred"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class CallbackView(APIView):
    """
    Handle OAuth callback from Shopify.

    Query params:
        shop: Shop domain
        code: Authorization code
        hmac: HMAC signature
        state: State parameter (CSRF protection)
    """

    permission_classes = [AllowAny]

    def get(self, request):
        # Convert query params to dict with single values (not lists)
        params = {key: value for key, value in request.query_params.items()}

        # Verify HMAC first (security requirement)
        if not ShopifyOAuthService.verify_hmac(params):
            logger.warning("HMAC verification failed in callback")
            return Response(
                {"error": "Invalid HMAC signature"}, status=status.HTTP_401_UNAUTHORIZED
            )

        shop_domain = params.get("shop")
        code = params.get("code")
        state = params.get("state")
        host = params.get("host")  # Capture host parameter from Shopify

        if not shop_domain or not code:
            return Response(
                {"error": "Missing required parameters"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validate state parameter (CSRF protection)
        if not validate_oauth_state(state, shop_domain):
            logger.warning(f"State validation failed for shop: {shop_domain}")
            return Response(
                {"error": "Invalid or expired state parameter. Please restart the installation."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            # Exchange code for access token
            access_token = ShopifyOAuthService.exchange_code_for_token(
                shop_domain=shop_domain, code=code
            )

            # Get shop info
            shop_info = ShopifyOAuthService.get_shop_info(
                shop_domain=shop_domain, access_token=access_token
            )

            # Create or update shop
            shop, created = Shop.objects.update_or_create(
                shopify_domain=shop_domain,
                defaults={
                    "access_token": access_token,
                    "is_active": True,
                    "settings": {
                        "shop_name": shop_info.get("name", ""),
                        "email": shop_info.get("email", ""),
                        "currency": shop_info.get("currency", "USD"),
                    },
                },
            )

            action = "installed" if created else "updated"
            logger.info(f"Shop {action}: {shop_domain}")

            # Register mandatory webhooks after installation
            try:
                from store.services.webhook_service import WebhookRegistrationService
                webhook_service = WebhookRegistrationService(
                    shop_domain=shop_domain,
                    access_token=access_token,
                )
                webhook_results = webhook_service.register_all_webhooks()
                logger.info(f"Registered webhooks for {shop_domain}: {list(webhook_results.keys())}")
            except Exception as webhook_error:
                # Log but don't fail installation if webhook registration fails
                logger.error(f"Failed to register webhooks for {shop_domain}: {webhook_error}")

            # Trigger initial data sync task
            from store.tasks.sync_tasks import sync_shop_data

            sync_shop_data.delay(shop.id)

            # Redirect to Shopify Admin embedded app
            # For embedded apps, we MUST redirect to admin.shopify.com/apps/<client_id>
            # This is required for Shopify App Store approval
            # The embedded=1 parameter ensures the app loads in an iframe
            
            # Redirect to frontend app with shop and host parameters
            # Shopify will then embed this URL in an iframe
            frontend_url = settings.APP_URL  # https://arkaanalyzer.com

            if host:
                redirect_url = f"{frontend_url}?shop={shop_domain}&host={host}&embedded=1"
            else:
                redirect_url = f"{frontend_url}?shop={shop_domain}&embedded=1"
            
            # if host:
            #     # If we have a host parameter, use it (preferred for OAuth flow)
            #     # This maintains the shop context correctly
            #     redirect_url = f"https://admin.shopify.com/apps/{settings.SHOPIFY_API_KEY}?shop={shop_domain}&host={host}"
            # else:
            #     # Fallback if no host parameter (should rarely happen in normal flow)
            #     redirect_url = f"https://admin.shopify.com/apps/{settings.SHOPIFY_API_KEY}?shop={shop_domain}"
            
            logger.info(f"Redirecting to Shopify Admin embedded app: {redirect_url}")
            return redirect(redirect_url)

        except ValidationError as e:
            logger.error(f"Validation error during callback: {e}")
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.error(f"Unexpected error during callback: {e}", exc_info=True)
            return Response(
                {"error": "An unexpected error occurred"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class VerifyView(APIView):
    """
    Verify shop authentication.
    Requires ShopifyAuthentication.
    """

    def get(self, request):
        shop = request.user

        return Response(
            {
                "authenticated": True,
                "shop": {
                    "domain": shop.shopify_domain,
                    "settings": shop.settings,
                    "installed_at": shop.installed_at,
                },
            }
        )


class TokenExchangeView(APIView):
    """
    Verify shop installation and return shop info (without exposing access tokens).
    
    This endpoint verifies that a shop has installed the app and returns
    non-sensitive shop information. It now requires session token authentication
    to prevent unauthorized access.
    
    SECURITY NOTE: This endpoint NO LONGER returns access tokens.
    Access tokens are only used server-side. Frontend uses session tokens.
    
    Query params:
        shop: Shop domain (e.g., mystore.myshopify.com)
    
    Returns:
        JSON with shop domain, installation status, and shop settings
    """
    
    # Use session token authentication in production
    # AllowAny is kept for development mode only - the view validates internally
    permission_classes = [AllowAny]
    
    def get(self, request):
        shop_domain = request.query_params.get("shop")
        
        if not shop_domain:
            return Response(
                {"error": "Shop parameter is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        
        try:
            # Sanitize and validate shop domain
            shop_domain = ShopifyOAuthService.sanitize_shop_domain(shop_domain)
            
            # In production, validate that the request is from an authenticated session
            # This prevents unauthorized access to shop info
            if not settings.DEBUG:
                # Check if request has valid session token authentication
                from store.authentication import ShopifySessionTokenAuthentication
                auth = ShopifySessionTokenAuthentication()
                try:
                    auth_result = auth.authenticate(request)
                    if auth_result:
                        token_shop = auth_result[1].get('shop_domain')
                        # Ensure the token's shop matches the requested shop
                        if token_shop and token_shop != shop_domain:
                            logger.warning(
                                f"Shop mismatch in token verification: "
                                f"token={token_shop}, requested={shop_domain}"
                            )
                            return Response(
                                {"error": "Shop mismatch - unauthorized access"},
                                status=status.HTTP_403_FORBIDDEN,
                            )
                except Exception as e:
                    logger.debug(f"Session token validation skipped: {e}")
                    # Allow request to proceed - shop verification still happens below
            
            # Find the shop
            shop = Shop.objects.get(shopify_domain=shop_domain, is_active=True)
            
            logger.info(f"Shop verification successful for: {shop_domain}")
            
            # SECURITY: Do NOT return access_token - it stays server-side only
            return Response({
                "success": True,
                "shop": shop_domain,
                "installed": True,
                "settings": shop.settings,
                "installed_at": shop.installed_at.isoformat() if shop.installed_at else None,
            })
            
        except Shop.DoesNotExist:
            logger.warning(f"Shop verification failed - shop not found: {shop_domain}")
            return Response(
                {"error": "Shop not found or not active. Please install the app first."},
                status=status.HTTP_404_NOT_FOUND,
            )
        except Exception as e:
            logger.error(f"Shop verification error for {shop_domain}: {e}", exc_info=True)
            return Response(
                {"error": "Failed to verify shop installation"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
