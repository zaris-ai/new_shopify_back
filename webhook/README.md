# Webhook App

Handles Shopify webhooks for real-time order and customer tracking.

## Supported Webhooks

### 1. orders/create
- **Endpoint**: `/api/webhooks/orders-create/`
- **Purpose**: Track new orders and update customer behavior
- **Actions**:
  - Creates/updates CustomerProfile
  - Records CustomerPurchaseHistory
  - Updates customer segments (VIP, loyal, etc.)
  - Calculates customer preferences

### 2. orders/updated
- **Endpoint**: `/api/webhooks/orders-updated/`
- **Purpose**: Handle order status changes
- **Actions**:
  - Marks orders as cancelled/refunded
  - Updates fulfillment status
  - Recalculates customer metrics excluding cancelled orders
  - Tracks order state transitions (pending → paid)

### 3. products/update
- **Endpoint**: `/api/webhooks/products-update/`
- **Purpose**: Sync product data when products are updated in Shopify
- **Actions**:
  - Logs product update event
  - TODO: Trigger background product sync

### 4. app/uninstalled
- **Endpoint**: `/api/webhooks/app-uninstalled/`
- **Purpose**: Handle merchant uninstalling the app
- **Actions**:
  - Deactivates shop (sets `is_active=False`)
  - Logs uninstall event

## Security

All webhooks verify Shopify HMAC signature using `ShopifyOAuthService.verify_webhook_hmac()`.

## Configuration in Shopify

Register these webhooks in your Shopify app settings:

```
orders/create → https://yourdomain.com/api/webhooks/orders-create/
orders/updated → https://yourdomain.com/api/webhooks/orders-updated/
products/update → https://yourdomain.com/api/webhooks/products-update/
app/uninstalled → https://yourdomain.com/api/webhooks/app-uninstalled/
```

## URL Pattern

```python
path('api/webhooks/<str:topic>/', WebhookHandlerView.as_view())
```

Topic format: `orders-create`, `products-update` (Shopify uses hyphens, we convert to underscores internally)
