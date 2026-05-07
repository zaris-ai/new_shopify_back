# Webhook GraphQL Integration

## Overview

Webhook handlers now use **GraphQL** to fetch complete data when webhook notifications are received, following the same pattern used in the `customer_analyze` module.

## What Changed

### 1. **New GraphQL Service** ([webhook/graphql_service.py](webhook/graphql_service.py))
   - Extends `ShopifyGraphQLService`
   - Provides methods to fetch complete order, product, and customer data
   - Methods:
     - `get_order_by_id()` - Fetch complete order with customer, line items, addresses
     - `get_customer_by_id()` - Fetch complete customer with orders history
     - `get_product_by_id()` - Inherited from parent class

### 2. **Updated URL Routes** ([webhook/urls.py](webhook/urls.py))
   - Changed from `<str:topic>` to `<path:topic>`
   - Now handles topics with slashes: `/api/webhooks/orders/create`
   - Both with and without trailing slash

### 3. **Enhanced Webhook Handlers** ([webhook/views.py](webhook/views.py))
   - **Order Create**: Uses GraphQL to fetch full order data, then calls `process_order_graphql()`
   - **Order Update**: Fetches order via GraphQL, logs detailed status
   - **Product Update/Create**: Fetches product via GraphQL with complete variant data
   - **Product Delete**: Uses webhook payload (product no longer exists in Shopify)

### 4. **New Service Method** ([store/services/customer_behavior_service.py](store/services/customer_behavior_service.py))
   - `process_order_graphql()` - Processes orders from GraphQL format
   - Handles different field names (e.g., `firstName` vs `first_name`)
   - Extracts data from nested GraphQL structure

## Benefits

✅ **Complete Data**: Get all order/product fields, not just what's in the webhook  
✅ **Consistent Pattern**: Same approach as customer analytics  
✅ **Future-Proof**: GraphQL is Shopify's recommended API  
✅ **Better Debugging**: Full data visibility for troubleshooting  
✅ **Flexible URLs**: Accepts both `/orders-create` and `/orders/create`

## Example Flow

```
1. Shopify sends webhook: POST /api/webhooks/orders/create
2. Webhook handler extracts order ID from payload
3. Handler calls WebhookGraphQLService.get_order_by_id(order_id)
4. GraphQL returns complete order data with:
   - Full customer details
   - All line items with product info
   - Shipping & billing addresses
   - Discount codes
   - Financial & fulfillment status
5. Data is processed via process_order_graphql()
6. Customer profile is updated with complete information
```

## GraphQL Queries Used

### Order Query
```graphql
query getOrder($id: ID!) {
  order(id: $id) {
    id, name, email, customer { ... }
    lineItems { ... }
    totalPriceSet { ... }
    # ... complete order data
  }
}
```

### Product Query
```graphql
query getProduct($id: ID!) {
  product(id: $id) {
    id, title, status
    variants { ... }
    images { ... }
    # ... complete product data
  }
}
```

## Testing

Restart your Django server to load the changes:

```bash
cd back
python manage.py runserver
```

Send a test webhook:
```bash
curl -X POST http://localhost:8000/api/webhooks/orders/create \
  -H "X-Shopify-Hmac-Sha256: <hmac>" \
  -H "X-Shopify-Shop-Domain: avidarta.myshopify.com" \
  -d '{"id": "6358653665469"}'
```

Check logs for:
```
INFO: Fetched order 6358653665469 via GraphQL
INFO: Recorded purchase (GraphQL) for customer@example.com: $99.99
```

## Notes

- The old `process_order()` method is still available for backward compatibility
- Webhook payloads are now primarily used to extract IDs, not full data
- GraphQL rate limiting is handled automatically with retries
- All errors are logged but return 200 OK to Shopify (to avoid retries)
