"""
Webhook GraphQL Service - Fetch detailed data using GraphQL when webhooks are received.

This service provides GraphQL queries to fetch complete order and product information
when webhook notifications are received from Shopify.
"""

from store.services.shop_graphql_service import ShopifyGraphQLService
from typing import Dict, Optional
import logging

logger = logging.getLogger(__name__)


class WebhookGraphQLService(ShopifyGraphQLService):
    """
    Extended GraphQL service for webhook processing.
    
    Fetches detailed information about orders and products when webhooks are received.
    """
    
    # ===== ORDERS =====
    
    def get_order_by_id(self, order_id: str) -> Optional[Dict]:
        """
        Fetch a single order by ID using GraphQL.
        
        Args:
            order_id: Order ID (e.g., "gid://shopify/Order/123" or just "123")
            
        Returns:
            Dict with order data or None if not found
            
        Reference: https://shopify.dev/docs/api/admin-graphql/2025-01/queries/order
        """
        # Normalize ID to GraphQL format
        if not order_id.startswith("gid://"):
            order_id = f"gid://shopify/Order/{order_id}"
        
        query_str = """
        query getOrder($id: ID!) {
            order(id: $id) {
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

                lineItems(first: 100) {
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
        }
        """
        
        variables = {"id": order_id}
        
        try:
            response = self._make_request(query_str, variables)
            order_data = response.get("data", {}).get("order")
            
            if not order_data:
                logger.warning(f"Order not found: {order_id}")
                return None
            
            return self._transform_order_node(order_data)
        except Exception as e:
            logger.error(f"Error fetching order {order_id}: {e}")
            return None
    
    # ===== CUSTOMERS =====
    
    def get_customer_by_id(self, customer_id: str) -> Optional[Dict]:
        """
        Fetch a single customer by ID using GraphQL.
        
        Args:
            customer_id: Customer ID (e.g., "gid://shopify/Customer/123" or just "123")
            
        Returns:
            Dict with customer data or None if not found
        """
        # Normalize ID to GraphQL format
        if not customer_id.startswith("gid://"):
            customer_id = f"gid://shopify/Customer/{customer_id}"
        
        query_str = """
        query getCustomer($id: ID!) {
            customer(id: $id) {
                id
                email
                firstName
                lastName
                phone
                createdAt
                updatedAt
                tags
                note
                verifiedEmail
                taxExempt
                addresses {
                    firstName
                    lastName
                    address1
                    address2
                    city
                    province
                    country
                    zip
                    phone
                }
            }
        }
        """
        
        variables = {"id": customer_id}
        
        try:
            response = self._make_request(query_str, variables)
            customer_data = response.get("data", {}).get("customer")
            
            if not customer_data:
                logger.warning(f"Customer not found: {customer_id}")
                return None
            
            return self._transform_customer_response(customer_data)
        except Exception as e:
            logger.error(f"Error fetching customer {customer_id}: {e}")
            return None
    
    def _transform_customer_response(self, node: Dict) -> Dict:
        """Transform GraphQL customer response to simplified format."""
        
        return {
            "id": self.extract_numeric_id(node.get("id", "")),
            "email": node.get("email"),
            "firstName": node.get("firstName"),
            "lastName": node.get("lastName"),
            "phone": node.get("phone"),
            "createdAt": node.get("createdAt"),
            "updatedAt": node.get("updatedAt"),
            "tags": node.get("tags", []),
            "note": node.get("note"),
            "verifiedEmail": node.get("verifiedEmail"),
            "taxExempt": node.get("taxExempt"),
            "addresses": node.get("addresses", []),
        }
