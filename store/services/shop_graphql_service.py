"""
Shopify GraphQL Admin API service.

This service replaces deprecated REST API endpoints with GraphQL equivalents.
Reference: https://shopify.dev/docs/api/admin-graphql

IMPORTANT: As of April 2024, the following REST endpoints are deprecated:
- /admin/api/{version}/products.json
- /admin/api/{version}/variants/{variant_id}.json

Migration deadline: April 1, 2025
"""

import requests
from typing import Dict, List, Optional, Any
from django.conf import settings
from django.core.exceptions import ValidationError
import logging
import time
import json

logger = logging.getLogger(__name__)


class ShopifyGraphQLService:
    """
    Service for making GraphQL requests to Shopify Admin API.

    Handles:
    - GraphQL queries and mutations
    - Pagination using cursor-based approach
    - Rate limiting and retries
    - Error handling with detailed logging
    """

    API_VERSION = getattr(settings, "SHOPIFY_API_VERSION", "2025-01")
    MAX_RETRIES = 3
    RATE_LIMIT_DELAY = 0.5  # seconds

    def __init__(self, shop_domain: str, access_token: str):
        """
        Initialize Shopify GraphQL service.

        Args:
            shop_domain: Shop's myshopify.com domain
            access_token: OAuth access token
        """
        self.shop_domain = shop_domain
        self.access_token = access_token
        self.graphql_url = f"https://{shop_domain}/admin/api/{self.API_VERSION}/graphql.json"

    def _get_headers(self) -> Dict[str, str]:
        """Get request headers with authentication."""
        return {
            "X-Shopify-Access-Token": self.access_token,
            "Content-Type": "application/json",
        }

    def _make_request(self, query: str, variables: Optional[Dict] = None) -> Dict:
        """
        Make GraphQL request with error handling and rate limiting.

        Args:
            query: GraphQL query or mutation string
            variables: Variables for the query

        Returns:
            Response data dict

        Raises:
            ValidationError: If request fails
        """
        headers = self._get_headers()
        payload = {"query": query}
        
        if variables:
            payload["variables"] = variables

        for attempt in range(self.MAX_RETRIES):
            try:
                response = requests.post(
                    self.graphql_url,
                    headers=headers,
                    json=payload,
                    timeout=30,
                )

                # Handle rate limiting
                if response.status_code == 429:
                    retry_after = int(response.headers.get("Retry-After", 2))
                    logger.warning(f"Rate limited. Retrying after {retry_after}s")
                    time.sleep(retry_after)
                    continue

                response.raise_for_status()
                data = response.json()

                # Check for GraphQL errors
                if "errors" in data:
                    error_messages = [err.get("message", str(err)) for err in data["errors"]]
                    logger.error(f"GraphQL errors: {error_messages}")
                    raise ValidationError(f"GraphQL errors: {', '.join(error_messages)}")

                return data

            except requests.RequestException as e:
                logger.error(f"GraphQL request failed (attempt {attempt + 1}): {e}")
                if attempt == self.MAX_RETRIES - 1:
                    raise ValidationError(f"GraphQL request failed: {str(e)}")
                time.sleep(self.RATE_LIMIT_DELAY * (attempt + 1))

        raise ValidationError("Max retries exceeded")

    # ===== PRODUCTS - GraphQL Queries =====

    def get_products(
        self,
        first: int = 50,
        after: Optional[str] = None,
        query: Optional[str] = None
    ) -> Dict:
        """
        Fetch products using GraphQL (replaces REST /products.json).

        Args:
            first: Number of products to fetch (max 250)
            after: Cursor for pagination
            query: Search query (e.g., "status:active")

        Returns:
            Dict with structure:
            {
                "products": [
                    {
                        "id": "gid://shopify/Product/123",
                        "title": "Product Name",
                        "status": "ACTIVE",
                        "variants": [
                            {
                                "id": "gid://shopify/ProductVariant/456",
                                "price": "19.99",
                                "inventoryQuantity": 10,
                                "sku": "ABC123"
                            }
                        ]
                    }
                ],
                "pageInfo": {
                    "hasNextPage": true,
                    "hasPreviousPage": false,
                    "endCursor": "eyJsYXN0X2lkIjo...",
                    "startCursor": "eyJsYXN0X2lkIjo..."
                }
            }

        Reference: https://shopify.dev/docs/api/admin-graphql/2025-01/queries/products
        """
        first = min(first, 250)  # Shopify max is 250

        query_str = """
        query getProducts($first: Int!, $after: String, $query: String) {
            products(first: $first, after: $after, query: $query) {
                edges {
                    node {
                        id
                        title
                        handle
                        status
                        vendor
                        productType
                        createdAt
                        updatedAt
                        publishedAt
                        tags
                        totalInventory
                        variants(first: 100) {
                            edges {
                                node {
                                    id
                                    title
                                    price
                                    compareAtPrice
                                    sku
                                    inventoryQuantity
                                    availableForSale
                                    barcode
                                }
                            }
                        }
                        images(first: 1) {
                            edges {
                                node {
                                    url
                                    altText
                                }
                            }
                        }
                    }
                    cursor
                }
                pageInfo {
                    hasNextPage
                    hasPreviousPage
                    startCursor
                    endCursor
                }
            }
        }
        """

        variables = {
            "first": first,
            "after": after,
            "query": query,
        }

        response = self._make_request(query_str, variables)
        
        # Transform response to a more usable format
        return self._transform_products_response(response)

    def _normalize_product_node(self, node: Dict) -> Dict:
        """
        Normalize a raw GraphQL product node to a consistent snake_case dict.

        Handles:
        - GID extraction for product and variant IDs
        - camelCase → snake_case key rename
        - UPPERCASE status → lowercase
        - Unwrapping variants/images edges structures
        - image "url" key → "src" for REST/normalized compat

        Returns a dict with the following keys:
            id, title, handle, status, vendor, product_type,
            created_at, updated_at, published_at, tags, total_inventory,
            variants (list of snake_case dicts), images (list with "src" key)
        """
        # Unwrap variants from GraphQL edges or accept flat list
        raw_variants = node.get("variants", {})
        if isinstance(raw_variants, dict):
            variant_edges = raw_variants.get("edges", [])
            variant_nodes = [ve.get("node", {}) for ve in variant_edges]
        elif isinstance(raw_variants, list):
            variant_nodes = raw_variants
        else:
            variant_nodes = []

        variants = []
        for vn in variant_nodes:
            variants.append({
                "id": self.extract_numeric_id(vn.get("id", "") or ""),
                "title": vn.get("title"),
                "price": vn.get("price"),
                "compare_at_price": vn.get("compareAtPrice") or vn.get("compare_at_price"),
                "sku": vn.get("sku", ""),
                "inventory_quantity": (
                    vn.get("inventoryQuantity")
                    if vn.get("inventoryQuantity") is not None
                    else vn.get("inventory_quantity")
                ),
                "available_for_sale": (
                    vn.get("availableForSale")
                    if vn.get("availableForSale") is not None
                    else vn.get("available_for_sale")
                ),
                "barcode": vn.get("barcode"),
            })

        # Unwrap images from GraphQL edges or accept flat list
        raw_images = node.get("images", {})
        if isinstance(raw_images, dict):
            image_edges = raw_images.get("edges", [])
            image_nodes = [ie.get("node", {}) for ie in image_edges]
        elif isinstance(raw_images, list):
            image_nodes = raw_images
        else:
            image_nodes = []

        images = []
        for img in image_nodes:
            images.append({
                "src": img.get("url") or img.get("src"),
                "alt_text": img.get("altText") or img.get("alt_text"),
            })

        return {
            "id": self.extract_numeric_id(str(node.get("id", ""))),
            "title": node.get("title", ""),
            "handle": node.get("handle", ""),
            "status": (node.get("status") or "active").lower(),
            "vendor": node.get("vendor", ""),
            "product_type": node.get("productType") or node.get("product_type", ""),
            "created_at": node.get("createdAt") or node.get("created_at", ""),
            "updated_at": node.get("updatedAt") or node.get("updated_at", ""),
            "published_at": node.get("publishedAt") or node.get("published_at"),
            "tags": node.get("tags", []),
            "total_inventory": (
                node.get("totalInventory")
                if node.get("totalInventory") is not None
                else node.get("total_inventory")
            ),
            "variants": variants,
            "images": images,
        }

    def _transform_products_response(self, response: Dict) -> Dict:
        """Transform GraphQL response to normalized snake_case format."""
        products_data = response.get("data", {}).get("products", {})
        edges = products_data.get("edges", [])
        page_info = products_data.get("pageInfo", {})

        products = [
            self._normalize_product_node(edge.get("node", {}))
            for edge in edges
        ]

        return {
            "products": products,
            "pageInfo": page_info,
        }

    def get_product_by_id(self, product_id: str) -> Dict:
        """
        Fetch a single product by ID using GraphQL.

        Args:
            product_id: Product ID (e.g., "gid://shopify/Product/123" or just "123")

        Returns:
            Dict with product data

        Reference: https://shopify.dev/docs/api/admin-graphql/2025-01/queries/product
        """
        # Normalize ID to GraphQL format
        if not product_id.startswith("gid://"):
            product_id = f"gid://shopify/Product/{product_id}"

        query_str = """
        query getProduct($id: ID!) {
            product(id: $id) {
                id
                title
                status
                vendor
                productType
                createdAt
                updatedAt
                tags
                totalInventory
                description
                descriptionHtml
                variants(first: 100) {
                    edges {
                        node {
                            id
                            title
                            price
                            compareAtPrice
                            sku
                            inventoryQuantity
                            availableForSale
                            barcode
                        }
                    }
                }
                images(first: 10) {
                    edges {
                        node {
                            url
                            altText
                        }
                    }
                }
            }
        }
        """

        variables = {"id": product_id}
        response = self._make_request(query_str, variables)
        
        product_data = response.get("data", {}).get("product")
        if not product_data:
            raise ValidationError(f"Product not found: {product_id}")

        return self._transform_single_product(product_data)

    def _transform_single_product(self, node: Dict) -> Dict:
        """Transform single product node to simplified format."""
        # Transform variants
        variant_edges = node.get("variants", {}).get("edges", [])
        variants = []
        for variant_edge in variant_edges:
            variant_node = variant_edge.get("node", {})
            variants.append({
                "id": variant_node.get("id"),
                "title": variant_node.get("title"),
                "price": variant_node.get("price"),
                "compareAtPrice": variant_node.get("compareAtPrice"),
                "sku": variant_node.get("sku"),
                "inventoryQuantity": variant_node.get("inventoryQuantity"),
                "availableForSale": variant_node.get("availableForSale"),
                "barcode": variant_node.get("barcode"),
            })

        # Transform images
        image_edges = node.get("images", {}).get("edges", [])
        images = []
        for image_edge in image_edges:
            image_node = image_edge.get("node", {})
            images.append({
                "url": image_node.get("url"),
                "altText": image_node.get("altText"),
            })

        return {
            "id": node.get("id"),
            "title": node.get("title"),
            "status": node.get("status"),
            "vendor": node.get("vendor"),
            "productType": node.get("productType"),
            "createdAt": node.get("createdAt"),
            "updatedAt": node.get("updatedAt"),
            "tags": node.get("tags", []),
            "totalInventory": node.get("totalInventory"),
            "description": node.get("description"),
            "descriptionHtml": node.get("descriptionHtml"),
            "variants": variants,
            "images": images,
        }

    def get_product_variants(self, product_id: str, first: int = 100) -> List[Dict]:
        """
        Fetch variants for a specific product.

        Args:
            product_id: Product ID
            first: Number of variants to fetch

        Returns:
            List of variant dicts
        """
        if not product_id.startswith("gid://"):
            product_id = f"gid://shopify/Product/{product_id}"

        query_str = """
        query getProductVariants($id: ID!, $first: Int!) {
            product(id: $id) {
                id
                title
                variants(first: $first) {
                    edges {
                        node {
                            id
                            title
                            price
                            compareAtPrice
                            sku
                            inventoryQuantity
                            availableForSale
                            barcode
                            position
                        }
                    }
                }
            }
        }
        """

        variables = {"id": product_id, "first": min(first, 250)}
        response = self._make_request(query_str, variables)

        product = response.get("data", {}).get("product")
        if not product:
            return []

        variant_edges = product.get("variants", {}).get("edges", [])
        variants = []
        for edge in variant_edges:
            node = edge.get("node", {})
            variants.append({
                "id": node.get("id"),
                "title": node.get("title"),
                "price": node.get("price"),
                "compareAtPrice": node.get("compareAtPrice"),
                "sku": node.get("sku"),
                "inventoryQuantity": node.get("inventoryQuantity"),
                "availableForSale": node.get("availableForSale"),
                "barcode": node.get("barcode"),
                "position": node.get("position"),
            })

        return variants

    # ===== PRODUCTS - GraphQL Mutations =====

    def update_product(self, product_id: str, product_input: Dict) -> Dict:
        """
        Update product using GraphQL (replaces REST PUT /products/{id}.json).

        Args:
            product_id: Product ID
            product_input: Product update data, e.g.:
                {
                    "title": "New Title",
                    "status": "ACTIVE",
                    "vendor": "New Vendor"
                }

        Returns:
            Updated product data

        Reference: https://shopify.dev/docs/api/admin-graphql/2025-01/mutations/productUpdate
        """
        if not product_id.startswith("gid://"):
            product_id = f"gid://shopify/Product/{product_id}"

        mutation_str = """
        mutation productUpdate($input: ProductInput!) {
            productUpdate(input: $input) {
                product {
                    id
                    title
                    status
                    vendor
                    productType
                    updatedAt
                }
                userErrors {
                    field
                    message
                }
            }
        }
        """

        # Add ID to input
        input_data = {"id": product_id, **product_input}
        variables = {"input": input_data}

        response = self._make_request(mutation_str, variables)
        result = response.get("data", {}).get("productUpdate", {})

        # Check for user errors
        user_errors = result.get("userErrors", [])
        if user_errors:
            error_messages = [f"{err.get('field')}: {err.get('message')}" for err in user_errors]
            raise ValidationError(f"Product update failed: {', '.join(error_messages)}")

        return result.get("product", {})

    def update_product_variant(self, variant_id: str, variant_input: Dict) -> Dict:
        """
        Update product variant using GraphQL (replaces REST PUT /variants/{id}.json).

        This is the PRIMARY method for updating variant prices and inventory.

        Args:
            variant_id: Variant ID
            variant_input: Variant update data, e.g.:
                {
                    "price": "29.99",
                    "compareAtPrice": "39.99",
                    "sku": "NEW-SKU-123"
                }

        Returns:
            Updated variant data

        Reference: https://shopify.dev/docs/api/admin-graphql/2025-01/mutations/productVariantUpdate
        """
        if not variant_id.startswith("gid://"):
            variant_id = f"gid://shopify/ProductVariant/{variant_id}"

        mutation_str = """
        mutation productVariantUpdate($input: ProductVariantInput!) {
            productVariantUpdate(input: $input) {
                productVariant {
                    id
                    title
                    price
                    compareAtPrice
                    sku
                    inventoryQuantity
                    availableForSale
                    barcode
                    updatedAt
                }
                userErrors {
                    field
                    message
                }
            }
        }
        """

        # Add ID to input
        input_data = {"id": variant_id, **variant_input}
        variables = {"input": input_data}

        response = self._make_request(mutation_str, variables)
        result = response.get("data", {}).get("productVariantUpdate", {})

        # Check for user errors
        user_errors = result.get("userErrors", [])
        if user_errors:
            error_messages = [f"{err.get('field')}: {err.get('message')}" for err in user_errors]
            raise ValidationError(f"Variant update failed: {', '.join(error_messages)}")

        return result.get("productVariant", {})

    def bulk_update_product_variants(self, variants_data: List[Dict]) -> List[Dict]:
        """
        Update multiple product variants in bulk.

        Args:
            variants_data: List of variant updates, each with:
                {
                    "id": "gid://shopify/ProductVariant/123",
                    "price": "29.99",
                    ...
                }

        Returns:
            List of updated variants
        """
        updated_variants = []
        errors = []

        for variant_data in variants_data:
            variant_id = variant_data.pop("id")
            try:
                updated = self.update_product_variant(variant_id, variant_data)
                updated_variants.append(updated)
            except ValidationError as e:
                errors.append({"id": variant_id, "error": str(e)})
                logger.error(f"Failed to update variant {variant_id}: {e}")

        if errors:
            logger.warning(f"Bulk update completed with {len(errors)} errors: {errors}")

        return updated_variants

    # ===== ORDERS - GraphQL Queries =====

    def get_orders(
        self,
        first: int = 50,
        after: Optional[str] = None,
        query: Optional[str] = None,
    ) -> Dict:
        """
        Fetch orders using GraphQL (replaces REST /orders.json).

        Args:
            first: Number of orders to fetch (max 250)
            after: Cursor for pagination
            query: Search query filter (e.g., "created_at:>2025-01-01")

        Returns:
            Dict with orders list and pageInfo for pagination.
        """
        first = min(first, 250)

        query_str = """
        query getOrders($first: Int!, $after: String, $query: String) {
            orders(first: $first, after: $after, query: $query, sortKey: CREATED_AT) {
                edges {
                    node {
                        id
                        name
                        createdAt
                        updatedAt
                        cancelledAt
                        closedAt
                        processedAt

                        subtotalPriceSet {
                            shopMoney { amount currencyCode }
                        }
                        totalPriceSet {
                            shopMoney { amount currencyCode }
                        }
                        totalDiscountsSet {
                            shopMoney { amount currencyCode }
                        }
                        totalShippingPriceSet {
                            shopMoney { amount currencyCode }
                        }
                        totalTaxSet {
                            shopMoney { amount currencyCode }
                        }

                        displayFinancialStatus
                        displayFulfillmentStatus
                        test

                        lineItems(first: 50) {
                            edges {
                                node {
                                    id
                                    title
                                    quantity
                                    originalUnitPriceSet {
                                        shopMoney { amount currencyCode }
                                    }
                                    discountedUnitPriceSet {
                                        shopMoney { amount currencyCode }
                                    }
                                    variant {
                                        id
                                        title
                                        sku
                                        price
                                        product {
                                            id
                                            title
                                            productType
                                            vendor
                                            tags
                                        }
                                    }
                                }
                            }
                        }

                        discountCodes
                    }
                    cursor
                }
                pageInfo {
                    hasNextPage
                    hasPreviousPage
                    startCursor
                    endCursor
                }
            }
        }
        """

        variables = {
            "first": first,
            "after": after,
            "query": query,
        }

        response = self._make_request(query_str, variables)
        return self._transform_orders_response(response)

    def _transform_orders_response(self, response: Dict) -> Dict:
        """Transform GraphQL orders response to simplified format."""
        orders_data = response.get("data", {}).get("orders", {})
        edges = orders_data.get("edges", [])
        page_info = orders_data.get("pageInfo", {})

        orders = []
        for edge in edges:
            node = edge.get("node", {})
            orders.append(self._transform_order_node(node))

        return {
            "orders": orders,
            "pageInfo": page_info,
        }

    def _transform_order_node(self, node: Dict) -> Dict:
        """Transform a single GraphQL order node to simplified format."""
        # Customer data is intentionally NOT requested from GraphQL to avoid
        # requiring the read_customers scope (protected customer data).
        # Customer info is injected from webhook payloads where available.
        customer = None

        # Extract line items
        line_items = []
        line_item_edges = node.get("lineItems", {}).get("edges", [])
        for li_edge in line_item_edges:
            item_node = li_edge.get("node", {})
            variant = item_node.get("variant") or {}
            product = variant.get("product") or {}

            line_items.append({
                "id": self.extract_numeric_id(item_node.get("id", "")),
                "title": item_node.get("title"),
                "quantity": item_node.get("quantity"),
                "originalPrice": (item_node.get("originalUnitPriceSet") or {}).get("shopMoney", {}).get("amount"),
                "discountedPrice": (item_node.get("discountedUnitPriceSet") or {}).get("shopMoney", {}).get("amount"),
                "variant": {
                    "id": self.extract_numeric_id(variant.get("id", "")),
                    "title": variant.get("title"),
                    "sku": variant.get("sku"),
                    "price": variant.get("price"),
                },
                "product": {
                    "id": self.extract_numeric_id(product.get("id", "")),
                    "title": product.get("title"),
                    "productType": product.get("productType"),
                    "vendor": product.get("vendor"),
                    "tags": product.get("tags", []),
                },
            })

        return {
            "id": self.extract_numeric_id(node.get("id", "")),
            "name": node.get("name"),
            "createdAt": node.get("createdAt"),
            "updatedAt": node.get("updatedAt"),
            "cancelledAt": node.get("cancelledAt"),
            "closedAt": node.get("closedAt"),
            "processedAt": node.get("processedAt"),
            "subtotalPrice": (node.get("subtotalPriceSet") or {}).get("shopMoney", {}).get("amount"),
            "totalPrice": (node.get("totalPriceSet") or {}).get("shopMoney", {}).get("amount"),
            "totalDiscounts": (node.get("totalDiscountsSet") or {}).get("shopMoney", {}).get("amount"),
            "totalShipping": (node.get("totalShippingPriceSet") or {}).get("shopMoney", {}).get("amount"),
            "totalTax": (node.get("totalTaxSet") or {}).get("shopMoney", {}).get("amount"),
            "currency": (node.get("totalPriceSet") or {}).get("shopMoney", {}).get("currencyCode"),
            "financialStatus": node.get("displayFinancialStatus"),
            "fulfillmentStatus": node.get("displayFulfillmentStatus"),
            "test": node.get("test", False),
            "customer": customer,
            "lineItems": line_items,
            "discountCodes": node.get("discountCodes", []),
        }

    def get_all_orders(
        self,
        batch_size: int = 50,
        query: Optional[str] = None,
        max_orders: Optional[int] = None,
    ) -> List[Dict]:
        """
        Fetch all orders using cursor-based pagination.

        Args:
            batch_size: Orders per request (max 250)
            query: Optional Shopify query filter
            max_orders: Maximum orders to fetch (None = all)

        Returns:
            List of all order dicts
        """
        all_orders = []
        cursor = None
        has_next_page = True

        while has_next_page:
            if max_orders and len(all_orders) >= max_orders:
                break

            response = self.get_orders(first=batch_size, after=cursor, query=query)
            orders = response.get("orders", [])
            page_info = response.get("pageInfo", {})

            all_orders.extend(orders)

            has_next_page = page_info.get("hasNextPage", False)
            cursor = page_info.get("endCursor")

            logger.info(f"Fetched {len(orders)} orders (total: {len(all_orders)})")

            if has_next_page:
                time.sleep(self.RATE_LIMIT_DELAY)

        return all_orders[:max_orders] if max_orders else all_orders

    # ===== PAGINATION HELPERS =====

    def get_all_products(
        self,
        batch_size: int = 50,
        query: Optional[str] = None,
        max_products: Optional[int] = None
    ) -> List[Dict]:
        """
        Fetch all products using cursor-based pagination.

        Args:
            batch_size: Products per request
            query: Optional search query
            max_products: Maximum products to fetch (None = all)

        Returns:
            List of all products

        Example:
            service = ShopifyGraphQLService(shop, token)
            all_products = service.get_all_products(batch_size=50, query="status:active")
        """
        all_products = []
        cursor = None
        has_next_page = True

        while has_next_page:
            # Check if we've reached the limit
            if max_products and len(all_products) >= max_products:
                break

            response = self.get_products(first=batch_size, after=cursor, query=query)
            products = response.get("products", [])
            page_info = response.get("pageInfo", {})

            all_products.extend(products)
            
            has_next_page = page_info.get("hasNextPage", False)
            cursor = page_info.get("endCursor")

            logger.info(f"Fetched {len(products)} products (total: {len(all_products)})")

            # Add small delay to avoid rate limiting
            if has_next_page:
                time.sleep(self.RATE_LIMIT_DELAY)

        return all_products[:max_products] if max_products else all_products

    # ===== UTILITY METHODS =====

    @staticmethod
    def extract_numeric_id(gid: str) -> str:
        """
        Extract numeric ID from Shopify GID.

        Args:
            gid: GraphQL ID (e.g., "gid://shopify/Product/123")

        Returns:
            Numeric ID as string (e.g., "123")

        Example:
            numeric_id = ShopifyGraphQLService.extract_numeric_id("gid://shopify/Product/123")
            # Returns: "123"
        """
        if not gid or not gid.startswith("gid://"):
            return gid
        return gid.split("/")[-1]

    @staticmethod
    def build_gid(resource_type: str, numeric_id: str) -> str:
        """
        Build GraphQL ID from resource type and numeric ID.

        Args:
            resource_type: Type (e.g., "Product", "ProductVariant")
            numeric_id: Numeric ID

        Returns:
            GraphQL ID

        Example:
            gid = ShopifyGraphQLService.build_gid("Product", "123")
            # Returns: "gid://shopify/Product/123"
        """
        return f"gid://shopify/{resource_type}/{numeric_id}"
