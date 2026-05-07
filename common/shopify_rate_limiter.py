"""
Shopify API Rate Limiter with Exponential Backoff.

Implements Shopify's leaky bucket algorithm with:
- Exponential backoff for 429 responses
- GraphQL cost tracking
- Automatic retry with configurable limits
- Jitter to prevent thundering herd

Shopify API Rate Limits:
- REST API: 2 requests/second per app per store (bucket of 40)
- GraphQL Admin API: 50 points/second (bucket of 1000)
"""

import time
import random
import logging
from typing import Dict, Optional, Callable, Any
from functools import wraps
from dataclasses import dataclass, field
from threading import Lock
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


@dataclass
class RateLimitState:
    """Track rate limit state for a shop."""
    available_points: float = 1000.0  # GraphQL bucket size
    last_request_time: datetime = field(default_factory=datetime.now)
    restore_rate: float = 50.0  # Points restored per second
    consecutive_429s: int = 0
    lock: Lock = field(default_factory=Lock)


class ShopifyRateLimiter:
    """
    Rate limiter for Shopify API requests.
    
    Implements Shopify's leaky bucket algorithm with exponential backoff
    for handling 429 Too Many Requests responses.
    
    Usage:
        limiter = ShopifyRateLimiter()
        
        # For REST API
        response = limiter.execute_with_retry(
            lambda: requests.get(url, headers=headers),
            shop_domain="example.myshopify.com"
        )
        
        # For GraphQL
        response = limiter.execute_graphql_with_retry(
            lambda: requests.post(graphql_url, json=query),
            shop_domain="example.myshopify.com"
        )
    """
    
    # Configuration constants
    MAX_RETRIES = 5
    INITIAL_BACKOFF = 1.0  # seconds
    MAX_BACKOFF = 60.0  # seconds
    JITTER_FACTOR = 0.1  # 10% jitter
    
    # REST API limits
    REST_BUCKET_SIZE = 40
    REST_LEAK_RATE = 2  # requests per second
    
    # GraphQL API limits
    GRAPHQL_BUCKET_SIZE = 1000
    GRAPHQL_RESTORE_RATE = 50  # points per second
    GRAPHQL_MAX_QUERY_COST = 1000  # max cost per query
    
    def __init__(self):
        """Initialize rate limiter with per-shop tracking."""
        self._shop_states: Dict[str, RateLimitState] = {}
        self._global_lock = Lock()
    
    def _get_shop_state(self, shop_domain: str) -> RateLimitState:
        """Get or create rate limit state for a shop."""
        with self._global_lock:
            if shop_domain not in self._shop_states:
                self._shop_states[shop_domain] = RateLimitState()
            return self._shop_states[shop_domain]
    
    def _calculate_backoff(self, attempt: int, consecutive_429s: int) -> float:
        """
        Calculate exponential backoff with jitter.
        
        Formula: min(MAX_BACKOFF, INITIAL_BACKOFF * 2^attempt * (1 + random_jitter))
        
        Args:
            attempt: Current retry attempt number (0-indexed)
            consecutive_429s: Number of consecutive 429 responses
            
        Returns:
            Backoff time in seconds
        """
        # Base exponential backoff
        backoff = self.INITIAL_BACKOFF * (2 ** attempt)
        
        # Add extra delay for consecutive 429s
        if consecutive_429s > 2:
            backoff *= (1 + consecutive_429s * 0.5)
        
        # Add jitter to prevent thundering herd
        jitter = backoff * self.JITTER_FACTOR * random.random()
        backoff += jitter
        
        # Cap at maximum
        return min(backoff, self.MAX_BACKOFF)
    
    def _wait_for_capacity(self, shop_domain: str, required_points: float = 1) -> None:
        """
        Wait until there's capacity in the rate limit bucket.
        
        Args:
            shop_domain: Shop domain
            required_points: Points needed for the request
        """
        state = self._get_shop_state(shop_domain)
        
        with state.lock:
            now = datetime.now()
            elapsed = (now - state.last_request_time).total_seconds()
            
            # Restore points based on elapsed time
            restored = elapsed * state.restore_rate
            state.available_points = min(
                self.GRAPHQL_BUCKET_SIZE,
                state.available_points + restored
            )
            
            # Wait if insufficient capacity
            if state.available_points < required_points:
                wait_time = (required_points - state.available_points) / state.restore_rate
                logger.debug(
                    f"Rate limit: waiting {wait_time:.2f}s for capacity "
                    f"(shop: {shop_domain}, available: {state.available_points:.0f})"
                )
                time.sleep(wait_time)
                state.available_points = required_points
            
            state.last_request_time = now
    
    def _handle_rate_limit_response(
        self,
        response: Any,
        shop_domain: str,
        attempt: int
    ) -> Optional[float]:
        """
        Handle rate limit response and determine wait time.
        
        Args:
            response: HTTP response object
            shop_domain: Shop domain
            attempt: Current attempt number
            
        Returns:
            Wait time in seconds if rate limited, None otherwise
        """
        state = self._get_shop_state(shop_domain)
        
        # Check for 429 response
        if hasattr(response, 'status_code') and response.status_code == 429:
            state.consecutive_429s += 1
            
            # Try to get Retry-After header
            retry_after = response.headers.get('Retry-After')
            if retry_after:
                wait_time = float(retry_after)
            else:
                wait_time = self._calculate_backoff(attempt, state.consecutive_429s)
            
            logger.warning(
                f"Rate limited (429) for shop {shop_domain}. "
                f"Attempt {attempt + 1}/{self.MAX_RETRIES}. "
                f"Waiting {wait_time:.2f}s. "
                f"Consecutive 429s: {state.consecutive_429s}"
            )
            
            return wait_time
        
        # Reset consecutive 429 counter on success
        state.consecutive_429s = 0
        return None
    
    def _update_graphql_cost(
        self,
        response: Any,
        shop_domain: str
    ) -> None:
        """
        Update rate limit state based on GraphQL response cost.
        
        Args:
            response: GraphQL response with cost extension
            shop_domain: Shop domain
        """
        state = self._get_shop_state(shop_domain)
        
        try:
            # Parse GraphQL extensions for cost info
            if hasattr(response, 'json'):
                data = response.json()
            else:
                data = response
                
            extensions = data.get('extensions', {})
            cost = extensions.get('cost', {})
            
            if cost:
                actual_cost = cost.get('actualQueryCost', 0)
                throttle_status = cost.get('throttleStatus', {})
                
                with state.lock:
                    state.available_points = throttle_status.get(
                        'currentlyAvailable',
                        state.available_points - actual_cost
                    )
                    state.restore_rate = throttle_status.get(
                        'restoreRate',
                        self.GRAPHQL_RESTORE_RATE
                    )
                
                logger.debug(
                    f"GraphQL cost for {shop_domain}: "
                    f"actual={actual_cost}, "
                    f"available={state.available_points}, "
                    f"restore_rate={state.restore_rate}"
                )
                
        except Exception as e:
            logger.warning(f"Failed to parse GraphQL cost: {e}")
    
    def execute_with_retry(
        self,
        request_func: Callable[[], Any],
        shop_domain: str,
        max_retries: int = None
    ) -> Any:
        """
        Execute a REST API request with retry logic.
        
        Args:
            request_func: Function that makes the HTTP request
            shop_domain: Shop domain for rate limit tracking
            max_retries: Maximum retry attempts (default: MAX_RETRIES)
            
        Returns:
            Response from the request
            
        Raises:
            Exception: If all retries are exhausted
        """
        max_retries = max_retries or self.MAX_RETRIES
        last_exception = None
        
        for attempt in range(max_retries):
            try:
                # Wait for basic capacity (REST uses simpler limiting)
                if attempt > 0:
                    base_delay = self.INITIAL_BACKOFF * (2 ** (attempt - 1))
                    time.sleep(min(base_delay, self.MAX_BACKOFF / 2))
                
                response = request_func()
                
                # Check for rate limiting
                wait_time = self._handle_rate_limit_response(
                    response, shop_domain, attempt
                )
                
                if wait_time:
                    time.sleep(wait_time)
                    continue
                
                # Check for success
                if hasattr(response, 'status_code'):
                    if 200 <= response.status_code < 300:
                        return response
                    elif response.status_code >= 500:
                        # Server error - retry with backoff
                        logger.warning(
                            f"Server error ({response.status_code}) for {shop_domain}, "
                            f"attempt {attempt + 1}/{max_retries}"
                        )
                        wait_time = self._calculate_backoff(attempt, 0)
                        time.sleep(wait_time)
                        continue
                    else:
                        # Client error - don't retry (except 429 handled above)
                        return response
                
                return response
                
            except Exception as e:
                last_exception = e
                logger.error(
                    f"Request error for {shop_domain}, "
                    f"attempt {attempt + 1}/{max_retries}: {e}"
                )
                
                if attempt < max_retries - 1:
                    wait_time = self._calculate_backoff(attempt, 0)
                    time.sleep(wait_time)
        
        logger.error(
            f"All {max_retries} retries exhausted for {shop_domain}"
        )
        
        if last_exception:
            raise last_exception
        raise Exception(f"Max retries ({max_retries}) exceeded for {shop_domain}")
    
    def execute_graphql_with_retry(
        self,
        request_func: Callable[[], Any],
        shop_domain: str,
        estimated_cost: float = 50,
        max_retries: int = None
    ) -> Any:
        """
        Execute a GraphQL API request with cost-aware retry logic.
        
        Args:
            request_func: Function that makes the GraphQL request
            shop_domain: Shop domain for rate limit tracking
            estimated_cost: Estimated query cost for pre-flight check
            max_retries: Maximum retry attempts (default: MAX_RETRIES)
            
        Returns:
            Response from the request
            
        Raises:
            Exception: If all retries are exhausted
        """
        max_retries = max_retries or self.MAX_RETRIES
        last_exception = None
        
        for attempt in range(max_retries):
            try:
                # Wait for capacity based on estimated cost
                self._wait_for_capacity(shop_domain, estimated_cost)
                
                response = request_func()
                
                # Update cost tracking from response
                self._update_graphql_cost(response, shop_domain)
                
                # Check for rate limiting
                wait_time = self._handle_rate_limit_response(
                    response, shop_domain, attempt
                )
                
                if wait_time:
                    time.sleep(wait_time)
                    continue
                
                # Check for throttling in GraphQL response
                if hasattr(response, 'json'):
                    data = response.json()
                    if 'errors' in data:
                        for error in data.get('errors', []):
                            if 'THROTTLED' in str(error.get('extensions', {})):
                                wait_time = self._calculate_backoff(attempt, 1)
                                logger.warning(
                                    f"GraphQL throttled for {shop_domain}, "
                                    f"waiting {wait_time:.2f}s"
                                )
                                time.sleep(wait_time)
                                continue
                
                return response
                
            except Exception as e:
                last_exception = e
                logger.error(
                    f"GraphQL error for {shop_domain}, "
                    f"attempt {attempt + 1}/{max_retries}: {e}"
                )
                
                if attempt < max_retries - 1:
                    wait_time = self._calculate_backoff(attempt, 0)
                    time.sleep(wait_time)
        
        if last_exception:
            raise last_exception
        raise Exception(f"Max retries ({max_retries}) exceeded for {shop_domain}")


# Global rate limiter instance
rate_limiter = ShopifyRateLimiter()


def with_shopify_rate_limit(shop_domain_arg: str = 'shop_domain'):
    """
    Decorator for rate-limiting Shopify API calls.
    
    Usage:
        @with_shopify_rate_limit('shop_domain')
        def fetch_products(shop_domain: str, access_token: str):
            ...
    
    Args:
        shop_domain_arg: Name of the argument containing shop domain
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Extract shop domain from arguments
            shop_domain = kwargs.get(shop_domain_arg)
            if not shop_domain and args:
                # Try to get from positional args
                import inspect
                sig = inspect.signature(func)
                params = list(sig.parameters.keys())
                if shop_domain_arg in params:
                    idx = params.index(shop_domain_arg)
                    if idx < len(args):
                        shop_domain = args[idx]
            
            if shop_domain:
                return rate_limiter.execute_with_retry(
                    lambda: func(*args, **kwargs),
                    shop_domain
                )
            else:
                return func(*args, **kwargs)
        
        return wrapper
    return decorator
