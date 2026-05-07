"""
Enhanced Shopify Error Handler.

Provides comprehensive error handling for Shopify API interactions,
including:
- Categorized error responses (4xx, 5xx)
- Automatic retry recommendations
- User-friendly error messages
- Detailed logging for debugging
- Error tracking for analytics

Compliant with Shopify App Store requirements for error handling.
"""

import logging
from typing import Dict, Any, Optional, Tuple
from dataclasses import dataclass
from enum import Enum
from rest_framework.response import Response
from rest_framework import status
from django.core.exceptions import ValidationError

logger = logging.getLogger(__name__)


class ShopifyErrorCategory(Enum):
    """Categories of Shopify API errors."""
    AUTHENTICATION = "authentication"
    AUTHORIZATION = "authorization"
    RATE_LIMIT = "rate_limit"
    NOT_FOUND = "not_found"
    VALIDATION = "validation"
    SERVER_ERROR = "server_error"
    NETWORK = "network"
    UNKNOWN = "unknown"


@dataclass
class ShopifyError:
    """Structured error information from Shopify API."""
    category: ShopifyErrorCategory
    status_code: int
    message: str
    user_message: str
    retryable: bool
    retry_after: Optional[int] = None
    details: Optional[Dict[str, Any]] = None
    shopify_error_code: Optional[str] = None


class ShopifyErrorHandler:
    """
    Handler for Shopify API errors with user-friendly messages
    and appropriate retry recommendations.
    
    Usage:
        handler = ShopifyErrorHandler()
        
        try:
            response = api.get_products()
        except Exception as e:
            error = handler.handle_error(e, response)
            return handler.create_error_response(error)
    """
    
    # HTTP status code to error category mapping
    STATUS_CATEGORIES = {
        400: ShopifyErrorCategory.VALIDATION,
        401: ShopifyErrorCategory.AUTHENTICATION,
        402: ShopifyErrorCategory.AUTHORIZATION,  # Payment required
        403: ShopifyErrorCategory.AUTHORIZATION,
        404: ShopifyErrorCategory.NOT_FOUND,
        406: ShopifyErrorCategory.VALIDATION,
        422: ShopifyErrorCategory.VALIDATION,
        423: ShopifyErrorCategory.AUTHORIZATION,  # Locked
        429: ShopifyErrorCategory.RATE_LIMIT,
        500: ShopifyErrorCategory.SERVER_ERROR,
        502: ShopifyErrorCategory.SERVER_ERROR,
        503: ShopifyErrorCategory.SERVER_ERROR,
        504: ShopifyErrorCategory.SERVER_ERROR,
    }
    
    # User-friendly error messages
    USER_MESSAGES = {
        ShopifyErrorCategory.AUTHENTICATION: (
            "Authentication with Shopify failed. Please try reconnecting your store."
        ),
        ShopifyErrorCategory.AUTHORIZATION: (
            "This action is not authorized. The app may need additional permissions."
        ),
        ShopifyErrorCategory.RATE_LIMIT: (
            "Too many requests. Please wait a moment and try again."
        ),
        ShopifyErrorCategory.NOT_FOUND: (
            "The requested resource was not found in Shopify."
        ),
        ShopifyErrorCategory.VALIDATION: (
            "The request contained invalid data. Please check your input."
        ),
        ShopifyErrorCategory.SERVER_ERROR: (
            "Shopify is experiencing issues. Please try again in a few minutes."
        ),
        ShopifyErrorCategory.NETWORK: (
            "Network error connecting to Shopify. Please check your connection."
        ),
        ShopifyErrorCategory.UNKNOWN: (
            "An unexpected error occurred. Please try again."
        ),
    }
    
    # Retryable error categories
    RETRYABLE_CATEGORIES = {
        ShopifyErrorCategory.RATE_LIMIT,
        ShopifyErrorCategory.SERVER_ERROR,
        ShopifyErrorCategory.NETWORK,
    }
    
    def __init__(self, shop_domain: str = None):
        """
        Initialize error handler.
        
        Args:
            shop_domain: Optional shop domain for logging context
        """
        self.shop_domain = shop_domain
    
    def categorize_status_code(self, status_code: int) -> ShopifyErrorCategory:
        """
        Categorize HTTP status code into error category.
        
        Args:
            status_code: HTTP status code
            
        Returns:
            Error category
        """
        return self.STATUS_CATEGORIES.get(status_code, ShopifyErrorCategory.UNKNOWN)
    
    def parse_shopify_error(self, response: Any) -> Tuple[str, Optional[str], Dict]:
        """
        Parse error details from Shopify API response.
        
        Args:
            response: HTTP response object
            
        Returns:
            Tuple of (message, error_code, details)
        """
        message = "Unknown error"
        error_code = None
        details = {}
        
        try:
            if hasattr(response, 'json'):
                data = response.json()
            elif isinstance(response, dict):
                data = response
            else:
                data = {}
            
            # Try various Shopify error formats
            if 'errors' in data:
                errors = data['errors']
                if isinstance(errors, str):
                    message = errors
                elif isinstance(errors, dict):
                    # Field-level errors
                    error_messages = []
                    for field, error_list in errors.items():
                        if isinstance(error_list, list):
                            error_messages.extend([f"{field}: {e}" for e in error_list])
                        else:
                            error_messages.append(f"{field}: {error_list}")
                    message = "; ".join(error_messages)
                    details = errors
                elif isinstance(errors, list):
                    # GraphQL errors
                    messages = []
                    for error in errors:
                        if isinstance(error, dict):
                            messages.append(error.get('message', str(error)))
                            # Extract error code from extensions
                            extensions = error.get('extensions', {})
                            if 'code' in extensions:
                                error_code = extensions['code']
                        else:
                            messages.append(str(error))
                    message = "; ".join(messages)
                    details = {'errors': errors}
            
            elif 'error' in data:
                error_data = data['error']
                if isinstance(error_data, str):
                    message = error_data
                elif isinstance(error_data, dict):
                    message = error_data.get('message', str(error_data))
                    error_code = error_data.get('code')
            
            elif 'error_description' in data:
                message = data['error_description']
            
        except Exception as e:
            logger.warning(f"Failed to parse Shopify error response: {e}")
            if hasattr(response, 'text'):
                message = response.text[:500]  # Truncate long responses
        
        return message, error_code, details
    
    def handle_response(self, response: Any) -> Optional[ShopifyError]:
        """
        Handle Shopify API response and return error if present.
        
        Args:
            response: HTTP response object
            
        Returns:
            ShopifyError if error detected, None otherwise
        """
        if not hasattr(response, 'status_code'):
            return None
        
        status_code = response.status_code
        
        # Success responses
        if 200 <= status_code < 300:
            return None
        
        # Parse error details
        category = self.categorize_status_code(status_code)
        message, error_code, details = self.parse_shopify_error(response)
        
        # Get retry-after header for rate limits
        retry_after = None
        if status_code == 429:
            retry_after_header = response.headers.get('Retry-After')
            if retry_after_header:
                try:
                    retry_after = int(retry_after_header)
                except ValueError:
                    retry_after = 2
        
        # Create structured error
        error = ShopifyError(
            category=category,
            status_code=status_code,
            message=message,
            user_message=self.USER_MESSAGES.get(category, self.USER_MESSAGES[ShopifyErrorCategory.UNKNOWN]),
            retryable=category in self.RETRYABLE_CATEGORIES,
            retry_after=retry_after,
            details=details,
            shopify_error_code=error_code,
        )
        
        # Log error
        self._log_error(error)
        
        return error
    
    def handle_exception(self, exception: Exception) -> ShopifyError:
        """
        Handle Python exception during API call.
        
        Args:
            exception: Exception that was raised
            
        Returns:
            ShopifyError with appropriate category
        """
        import requests
        
        # Determine category based on exception type
        if isinstance(exception, requests.exceptions.Timeout):
            category = ShopifyErrorCategory.NETWORK
            message = "Request timed out"
        elif isinstance(exception, requests.exceptions.ConnectionError):
            category = ShopifyErrorCategory.NETWORK
            message = "Connection failed"
        elif isinstance(exception, requests.exceptions.RequestException):
            category = ShopifyErrorCategory.NETWORK
            message = str(exception)
        elif isinstance(exception, ValidationError):
            category = ShopifyErrorCategory.VALIDATION
            message = str(exception)
        else:
            category = ShopifyErrorCategory.UNKNOWN
            message = str(exception)
        
        error = ShopifyError(
            category=category,
            status_code=0,  # No HTTP status for exceptions
            message=message,
            user_message=self.USER_MESSAGES.get(category, self.USER_MESSAGES[ShopifyErrorCategory.UNKNOWN]),
            retryable=category in self.RETRYABLE_CATEGORIES,
        )
        
        self._log_error(error, exception=exception)
        
        return error
    
    def _log_error(self, error: ShopifyError, exception: Exception = None) -> None:
        """Log error with appropriate level and context."""
        context = {
            'shop_domain': self.shop_domain,
            'category': error.category.value,
            'status_code': error.status_code,
            'retryable': error.retryable,
        }
        
        if error.shopify_error_code:
            context['shopify_error_code'] = error.shopify_error_code
        
        log_message = (
            f"Shopify API Error: {error.message} | "
            f"Category: {error.category.value} | "
            f"Status: {error.status_code} | "
            f"Shop: {self.shop_domain or 'unknown'}"
        )
        
        # Log at appropriate level
        if error.category == ShopifyErrorCategory.RATE_LIMIT:
            logger.warning(log_message, extra=context)
        elif error.category == ShopifyErrorCategory.SERVER_ERROR:
            logger.error(log_message, extra=context, exc_info=exception)
        elif error.status_code >= 500:
            logger.error(log_message, extra=context, exc_info=exception)
        else:
            logger.info(log_message, extra=context)
    
    def create_error_response(self, error: ShopifyError) -> Response:
        """
        Create DRF Response from ShopifyError.
        
        Args:
            error: ShopifyError instance
            
        Returns:
            DRF Response with error details
        """
        response_data = {
            'error': True,
            'error_type': error.category.value,
            'message': error.user_message,
            'retryable': error.retryable,
        }
        
        # Add retry-after for rate limits
        if error.retry_after:
            response_data['retry_after'] = error.retry_after
        
        # Add details in debug mode
        from django.conf import settings
        if settings.DEBUG:
            response_data['debug'] = {
                'shopify_message': error.message,
                'status_code': error.status_code,
                'error_code': error.shopify_error_code,
                'details': error.details,
            }
        
        # Map to appropriate HTTP status
        http_status = self._map_to_http_status(error)
        
        response = Response(response_data, status=http_status)
        
        # Add Retry-After header for rate limits
        if error.retry_after:
            response['Retry-After'] = str(error.retry_after)
        
        return response
    
    def _map_to_http_status(self, error: ShopifyError) -> int:
        """Map ShopifyError to appropriate HTTP status code."""
        if error.status_code and 400 <= error.status_code < 600:
            return error.status_code
        
        status_mapping = {
            ShopifyErrorCategory.AUTHENTICATION: status.HTTP_401_UNAUTHORIZED,
            ShopifyErrorCategory.AUTHORIZATION: status.HTTP_403_FORBIDDEN,
            ShopifyErrorCategory.RATE_LIMIT: status.HTTP_429_TOO_MANY_REQUESTS,
            ShopifyErrorCategory.NOT_FOUND: status.HTTP_404_NOT_FOUND,
            ShopifyErrorCategory.VALIDATION: status.HTTP_400_BAD_REQUEST,
            ShopifyErrorCategory.SERVER_ERROR: status.HTTP_502_BAD_GATEWAY,
            ShopifyErrorCategory.NETWORK: status.HTTP_502_BAD_GATEWAY,
            ShopifyErrorCategory.UNKNOWN: status.HTTP_500_INTERNAL_SERVER_ERROR,
        }
        
        return status_mapping.get(error.category, status.HTTP_500_INTERNAL_SERVER_ERROR)


def handle_shopify_api_error(func):
    """
    Decorator to handle Shopify API errors in view functions.
    
    Usage:
        @handle_shopify_api_error
        def get_products(request):
            api = ShopifyAPIService(shop_domain, access_token)
            return Response(api.get_products())
    """
    from functools import wraps
    
    @wraps(func)
    def wrapper(*args, **kwargs):
        handler = ShopifyErrorHandler()
        
        try:
            return func(*args, **kwargs)
        except Exception as e:
            error = handler.handle_exception(e)
            return handler.create_error_response(error)
    
    return wrapper
