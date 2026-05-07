"""
Shopify API service for interacting with Shopify Admin API.

IMPORTANT: This service now uses GraphQL for products/variants as REST API is deprecated.
REST endpoints for products.json and variants.json were deprecated April 2024.
Deadline: April 1, 2025 for public apps.
"""

import requests
from typing import Dict, List, Optional
from django.conf import settings
from django.core.exceptions import ValidationError
import logging
import time

logger = logging.getLogger(__name__)

# Import GraphQL service
try:
    from .shop_graphql_service import ShopifyGraphQLService
    GRAPHQL_AVAILABLE = True
    logger.info("✅ GraphQL service loaded successfully")
except ImportError as e:
    GRAPHQL_AVAILABLE = False
    logger.error(f"❌ GraphQL service not available: {e}")
    logger.error("⚠️ App will use deprecated REST API - this must be fixed before April 2025!")


class ShopifyAPIService:
    """
    Service for making requests to Shopify Admin API.

    Handles:
    - API requests with authentication
    - Rate limiting
    - Error handling
    - Product, Order operations
    """

    API_VERSION = getattr(settings, "SHOPIFY_API_VERSION", "2025-10")
    MAX_RETRIES = 3
    RATE_LIMIT_DELAY = 0.5  # seconds

    def __init__(self, shop_domain: str, access_token: str, use_graphql: bool = True):
        """
        Initialize Shopify API service.

        Args:
            shop_domain: Shop's myshopify.com domain
            access_token: OAuth access token
            use_graphql: Use GraphQL instead of REST (default: True, recommended)
        """
        self.shop_domain = shop_domain
        self.access_token = access_token
        self.base_url = f"https://{shop_domain}/admin/api/{self.API_VERSION}"
        self.use_graphql = use_graphql and GRAPHQL_AVAILABLE
        
        # Initialize GraphQL service if available
        if self.use_graphql:
            self.graphql = ShopifyGraphQLService(shop_domain, access_token)
            logger.info("ShopifyAPIService initialized with GraphQL support")
        else:
            self.graphql = None
            if use_graphql and not GRAPHQL_AVAILABLE:
                logger.warning("GraphQL requested but not available - falling back to REST")
            else:
                logger.info("ShopifyAPIService initialized with REST API (deprecated)")

    def _get_headers(self) -> Dict[str, str]:
        """Get request headers with authentication."""
        return {
            "X-Shopify-Access-Token": self.access_token,
            "Content-Type": "application/json",
        }

    def _make_request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict] = None,
        params: Optional[Dict] = None,
    ) -> Dict:
        """
        Make API request with error handling and rate limiting.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE)
            endpoint: API endpoint path
            data: Request body data
            params: Query parameters

        Returns:
            Response data as dict

        Raises:
            ValidationError: If request fails
        """
        url = f"{self.base_url}/{endpoint}"
        headers = self._get_headers()

        for attempt in range(self.MAX_RETRIES):
            try:
                response = requests.request(
                    method=method,
                    url=url,
                    headers=headers,
                    json=data,
                    params=params,
                    timeout=30,
                )

                # Handle rate limiting
                if response.status_code == 429:
                    retry_after = int(response.headers.get("Retry-After", 2))
                    logger.warning(f"Rate limited. Retrying after {retry_after}s")
                    time.sleep(retry_after)
                    continue

                response.raise_for_status()
                return response.json()

            except requests.RequestException as e:
                logger.error(f"API request failed (attempt {attempt + 1}): {e}")
                if attempt == self.MAX_RETRIES - 1:
                    raise ValidationError(f"API request failed: {str(e)}")
                time.sleep(self.RATE_LIMIT_DELAY * (attempt + 1))

        raise ValidationError("Max retries exceeded")

    # ===== PRODUCTS =====

    def get_products(self, limit: int = 250, page_info: str = None) -> Dict:
        """
        Fetch products from Shopify.
        
        Now uses GraphQL by default (REST is deprecated as of April 2024).

        Args:
            limit: Number of products per page (max 250)
            page_info: Pagination cursor (for REST) or after cursor (for GraphQL)

        Returns:
            Dict with products list and pagination info
            
        Note:
            Return format is normalized between REST and GraphQL for compatibility.
        """
        if self.use_graphql:
            # Use GraphQL (recommended)
            result = self.graphql.get_products(first=limit, after=page_info)
            
            # Normalize response to match REST format for backward compatibility
            return {
                "products": result.get("products", []),
                "page_info": result.get("pageInfo", {}),
                # Add REST-like pagination for backward compatibility
                "next_page_info": result.get("pageInfo", {}).get("endCursor"),
                "has_next_page": result.get("pageInfo", {}).get("hasNextPage", False),
            }
        else:
            # Fallback to deprecated REST API
            logger.warning(
                "⚠️ Using deprecated REST API for products. "
                "Please migrate to GraphQL before April 1, 2025"
            )
            params = {"limit": min(limit, 250)}
            if page_info:
                params["page_info"] = page_info

            return self._make_request("GET", "products.json", params=params)

    def get_product(self, product_id: str) -> Dict:
        """
        Get single product by ID.
        
        Now uses GraphQL by default (REST is deprecated as of April 2024).
        
        Args:
            product_id: Product ID (numeric or GID format)
            
        Returns:
            Product dict
        """
        if self.use_graphql:
            # Use GraphQL (recommended)
            product = self.graphql.get_product(product_id)
            
            # Wrap in "product" key for REST compatibility
            return {"product": product}
        else:
            # Fallback to deprecated REST API
            logger.warning(
                "⚠️ Using deprecated REST API for product. "
                "Please migrate to GraphQL before April 1, 2025"
            )
            return self._make_request("GET", f"products/{product_id}.json")

    def update_product(self, product_id: str, product_data: Dict) -> Dict:
        """
        Update product details.
        
        Now uses GraphQL by default (REST is deprecated as of April 2024).
        
        Args:
            product_id: Product ID (numeric or GID format)
            product_data: Fields to update
            
        Returns:
            Updated product dict
        """
        if self.use_graphql:
            # Use GraphQL (recommended)
            # Note: GraphQL uses different field names (e.g., ACTIVE vs active)
            # Normalize status if present
            if "status" in product_data and isinstance(product_data["status"], str):
                product_data["status"] = product_data["status"].upper()
            
            product = self.graphql.update_product(product_id, product_data)
            
            # Wrap in "product" key for REST compatibility
            return {"product": product}
        else:
            # Fallback to deprecated REST API
            logger.warning(
                "⚠️ Using deprecated REST API for product update. "
                "Please migrate to GraphQL before April 1, 2025"
            )
            payload = {"product": product_data}
            return self._make_request("PUT", f"products/{product_id}.json", data=payload)

    def update_product_variant(self, variant_id: str, variant_data: Dict) -> Dict:
        """
        Update product variant (where price is actually stored).
        
        Now uses GraphQL by default (REST is deprecated as of April 2024).
        
        Args:
            variant_id: Variant ID (numeric or GID format)
            variant_data: Fields to update (price, compareAtPrice, sku, etc.)
            
        Returns:
            Updated variant dict
        """
        if self.use_graphql:
            # Use GraphQL (recommended)
            variant = self.graphql.update_product_variant(variant_id, variant_data)
            
            # Wrap in "variant" key for REST compatibility
            return {"variant": variant}
        else:
            # Fallback to deprecated REST API
            logger.warning(
                "⚠️ Using deprecated REST API for variant update. "
                "Please migrate to GraphQL before April 1, 2025"
            )
            payload = {"variant": variant_data}
            return self._make_request("PUT", f"variants/{variant_id}.json", data=payload)

    # ===== ORDERS =====

    def get_orders(
        self, limit: int = 250, status: str = "any", created_at_min: str = None
    ) -> Dict:
        """
        Fetch orders from Shopify.

        Now uses GraphQL by default (REST orders.json is deprecated for new apps).

        Args:
            limit: Number of orders per page
            status: Order status filter (ignored in GraphQL; use query parameter)
            created_at_min: Minimum creation date (ISO 8601)

        Returns:
            Dict with orders list and pagination info
        """
        if self.use_graphql:
            # Build Shopify search query for GraphQL
            query_parts = []
            if created_at_min:
                query_parts.append(f"created_at:>{created_at_min}")
            if status and status != "any":
                query_parts.append(f"status:{status}")
            # Exclude test orders
            query_parts.append("test:false")
            search_query = " AND ".join(query_parts) if query_parts else None

            result = self.graphql.get_orders(first=limit, query=search_query)
            return {
                "orders": result.get("orders", []),
                "page_info": result.get("pageInfo", {}),
                "next_page_info": result.get("pageInfo", {}).get("endCursor"),
                "has_next_page": result.get("pageInfo", {}).get("hasNextPage", False),
            }
        else:
            # Fallback to deprecated REST API
            logger.warning(
                "⚠️ Using deprecated REST API for orders. "
                "Please migrate to GraphQL."
            )
            params = {
                "limit": min(limit, 250),
                "status": status,
            }
            if created_at_min:
                params["created_at_min"] = created_at_min

            return self._make_request("GET", "orders.json", params=params)

    def get_orders_graphql_paginated(
        self, batch_size: int = 50, query: str = None, max_orders: int = None
    ) -> List:
        """
        Fetch all orders with full cursor-based pagination via GraphQL.

        Args:
            batch_size: Orders per page
            query: Shopify search query
            max_orders: Cap on total orders to fetch

        Returns:
            List of order dicts
        """
        if not self.use_graphql:
            raise ValueError("GraphQL is required for paginated order fetch")
        return self.graphql.get_all_orders(
            batch_size=batch_size, query=query, max_orders=max_orders
        )

    def get_order(self, order_id: str) -> Dict:
        """Get single order by ID."""
        return self._make_request("GET", f"orders/{order_id}.json")

    # ===== CUSTOMERS =====

    def get_customers(self, limit: int = 250) -> Dict:
        """Fetch customers from Shopify."""
        params = {"limit": min(limit, 250)}
        return self._make_request("GET", "customers.json", params=params)

    # ===== PRICE RULES & DISCOUNTS =====

    def get_price_rule(self, price_rule_id: str) -> Dict:
        """Get price rule by ID."""
        return self._make_request("GET", f"price_rules/{price_rule_id}.json")

    def update_price_rule(self, price_rule_id: str, price_rule_data: Dict) -> Dict:
        """Update existing price rule."""
        payload = {"price_rule": price_rule_data}
        return self._make_request(
            "PUT", f"price_rules/{price_rule_id}.json", data=payload
        )

    def delete_price_rule(self, price_rule_id: str) -> None:
        """Delete price rule."""
        self._make_request("DELETE", f"price_rules/{price_rule_id}.json")
        logger.info(f"Deleted price rule: {price_rule_id}")

    def get_discount_codes(self, price_rule_id: str) -> Dict:
        """Get discount codes for a price rule."""
        return self._make_request(
            "GET", f"price_rules/{price_rule_id}/discount_codes.json"
        )
