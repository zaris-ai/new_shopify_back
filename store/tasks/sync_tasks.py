"""
Celery tasks for data synchronization.
"""

from celery import shared_task
from django.utils import timezone
from django.core.exceptions import ValidationError
from store.models import Shop, ProductSnapshot, CustomerProfile
from store.services.shop_service import ShopifyAPIService
from store.services.customer_behavior_service import CustomerBehaviorService
from store.services.product_sales_metrics_service import ProductSalesMetricsService
import logging

logger = logging.getLogger(__name__)


@shared_task(name="store.tasks.sync_tasks.sync_shop_data", bind=True, max_retries=3)
def sync_shop_data(self, shop_id: int):
    """
    Sync products and orders from Shopify for a shop.

    Args:
        shop_id: Shop ID to sync
    """
    try:
        shop = Shop.objects.get(id=shop_id, is_active=True)
        logger.info(f"Starting data sync for shop: {shop.shopify_domain}")

        # Sync products
        sync_products.delay(shop_id)

        # Customer sync DISABLED for MVP — requires read_customers scope (PCD).
        # Customer profiles are created from order webhook data instead.
        # Re-enable after PCD approval:
        # sync_customers.delay(shop_id)

        # Sync orders - CRITICAL for real-time order data
        sync_shop_orders.delay(shop_id)

        # NOTE: sync timestamp is updated inside sync_shop_orders after orders
        # are actually fetched, not here, to avoid a race condition where
        # last_sync_at is set before the async order sync completes.

        logger.info(f"Completed data sync for shop: {shop.shopify_domain}")

    except Shop.DoesNotExist:
        logger.error(f"Shop not found: {shop_id}")
    except Exception as e:
        logger.error(f"Error syncing shop {shop_id}: {e}", exc_info=True)
        raise self.retry(exc=e, countdown=60 * (self.request.retries + 1))


@shared_task(name="store.tasks.sync_tasks.sync_products", bind=True, max_retries=3)
def sync_products(self, shop_id: int):
    """
    Sync products from Shopify.

    Args:
        shop_id: Shop ID
    """
    try:
        shop = Shop.objects.get(id=shop_id, is_active=True)
        
        # Try to decrypt access token with better error handling
        try:
            access_token = shop.get_access_token()
        except Exception as decrypt_error:
            logger.error(
                f"Failed to decrypt access token for shop {shop.shopify_domain}. "
                f"This usually means the SECRET_KEY has changed. "
                f"Please reinstall the app or update the token manually. Error: {decrypt_error}"
            )
            raise
        
        # IMPORTANT: Use GraphQL for products (REST is deprecated as of April 2024)
        api = ShopifyAPIService(
            shop_domain=shop.shopify_domain, 
            access_token=access_token,
            use_graphql=True  # Explicitly enforce GraphQL for product sync
        )

        # Fetch products from Shopify using GraphQL
        response = api.get_products(limit=250)
        products = response.get("products", [])

        synced_count = 0
        for product_data in products:
            _sync_product(shop, product_data)
            synced_count += 1

        logger.info(f"Synced {synced_count} products for shop: {shop.shopify_domain}")

    except Shop.DoesNotExist:
        logger.error(f"Shop not found: {shop_id}")
    except Exception as e:
        logger.error(f"Error syncing products for shop {shop_id}: {e}", exc_info=True)
        raise self.retry(exc=e, countdown=60 * (self.request.retries + 1))


def _sync_product(shop: Shop, product_data: dict):
    """
    Sync single product from a normalized snake_case product dict.

    Accepts data as produced by ShopifyGraphQLService._normalize_product_node
    (snake_case keys) or a legacy REST-style dict (also snake_case).

    The shopify_product_id is stored as a NUMERIC string (e.g. "123"),
    not a GraphQL GID (e.g. "gid://shopify/Product/123"), so that it
    matches the numeric IDs used in order line-item updates.

    Args:
        shop: Shop instance
        product_data: Normalized snake_case product dict
    """
    from store.services.shop_graphql_service import ShopifyGraphQLService

    raw_id = str(product_data.get("id", ""))
    # Normalize to numeric ID — handles both plain numeric and full GID inputs
    shopify_product_id = ShopifyGraphQLService.extract_numeric_id(raw_id)

    # Get first variant for pricing (normalized snake_case keys)
    variants = product_data.get("variants", [])
    first_variant = variants[0] if variants else {}

    price = first_variant.get("price", 0)
    compare_at_price = first_variant.get("compare_at_price")
    inventory = first_variant.get("inventory_quantity") or 0
    sku = first_variant.get("sku", "")

    # Get main image URL — normalized images use "src" key; REST also uses "src"
    images = product_data.get("images", [])
    image_url = None
    if images:
        image_url = images[0].get("src")

    # Handle tags — may be list (normalized/GraphQL) or comma-separated string (REST)
    tags_raw = product_data.get("tags", [])
    if isinstance(tags_raw, list):
        tags = tags_raw
    elif isinstance(tags_raw, str):
        tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
    else:
        tags = []

    published_at = product_data.get("published_at")

    ProductSnapshot.objects.update_or_create(
        shop=shop,
        shopify_product_id=shopify_product_id,
        defaults={
            "title": product_data.get("title", ""),
            "handle": product_data.get("handle", ""),
            "sku": sku,
            "price": price,
            "compare_at_price": compare_at_price,
            "inventory_quantity": inventory,
            "vendor": product_data.get("vendor", ""),
            "product_type": product_data.get("product_type", ""),
            "tags": tags,
            "variants_count": len(variants),
            "image_url": image_url,
            "status": (product_data.get("status") or "active").lower(),
            "published_at": published_at,
            "metadata": {
                "created_at": product_data.get("created_at", ""),
                "updated_at": product_data.get("updated_at", ""),
            },
        },
    )


@shared_task(name="store.tasks.sync_tasks.sync_customers", bind=True, max_retries=3)
def sync_customers(self, shop_id: int):
    """
    Sync customers from Shopify.

    Args:
        shop_id: Shop ID
    """
    try:
        shop = Shop.objects.get(id=shop_id, is_active=True)
        
        # Try to decrypt access token with better error handling
        try:
            access_token = shop.get_access_token()
        except Exception as decrypt_error:
            logger.error(
                f"Failed to decrypt access token for shop {shop.shopify_domain}. "
                f"This usually means the SECRET_KEY has changed. "
                f"Please reinstall the app or update the token manually. Error: {decrypt_error}"
            )
            raise
        
        api = ShopifyAPIService(
            shop_domain=shop.shopify_domain, access_token=access_token
        )

        # Fetch customers from Shopify
        response = api.get_customers(limit=250)
        customers = response.get("customers", [])

        synced_count = 0
        behavior_service = CustomerBehaviorService(shop)

        for customer_data in customers:
            _sync_customer(shop, customer_data, behavior_service)
            synced_count += 1

        logger.info(f"Synced {synced_count} customers for shop: {shop.shopify_domain}")

    except Shop.DoesNotExist:
        logger.error(f"Shop not found: {shop_id}")
    except ValidationError as e:
        error_msg = str(e)
        
        # Check if this is the "protected customer data" error
        if "protected customer data" in error_msg.lower():
            logger.error(
                f"❌ PROTECTED CUSTOMER DATA ERROR for shop {shop_id}\n"
                f"Shopify requires apps to be approved before accessing customer data via REST API.\n"
                f"\n"
                f"SOLUTIONS:\n"
                f"1. Use GraphQL API instead (doesn't require approval for development)\n"
                f"2. Submit app for Shopify review to get REST API access\n"
                f"3. For development: Use test data or webhooks to populate customer info\n"
                f"\n"
                f"See: https://shopify.dev/docs/apps/launch/protected-customer-data\n"
                f"\n"
                f"Stopping retries to prevent spam."
            )
            # Don't retry for protected data errors - it won't work without approval
            return
        
        # Check if this is a 403 Forbidden error (permission/scope issue)
        if "403" in error_msg and "Forbidden" in error_msg:
            logger.error(
                f"Permission denied for shop {shop_id}. "
                f"The app likely needs to be reinstalled with updated scopes. "
                f"Marking sync as failed but keeping shop active."
            )
            # Don't retry indefinitely for permission errors
            if self.request.retries >= 2:
                logger.warning(f"Max retries reached for permission error on shop {shop_id}. Stopping retries.")
                return
        
        # Retry for other validation errors
        logger.error(f"Error syncing customers for shop {shop_id}: {e}")
        raise self.retry(exc=e, countdown=60 * (self.request.retries + 1))
    except Exception as e:
        logger.error(f"Error syncing customers for shop {shop_id}: {e}", exc_info=True)
        raise self.retry(exc=e, countdown=60 * (self.request.retries + 1))


def _sync_customer(
    shop: Shop, customer_data: dict, behavior_service: CustomerBehaviorService
):
    """
    Sync single customer from Shopify data.

    Args:
        shop: Shop instance
        customer_data: Customer data from Shopify API
        behavior_service: CustomerBehaviorService instance
    """
    try:
        customer_id = str(customer_data.get("id"))
        email = customer_data.get("email")
        
        # Email is optional - some test customers may not have one
        if not email:
            logger.info(f"Customer {customer_id} has no email, using ID as identifier")

        # Extract customer information
        first_name = customer_data.get("first_name", "")
        last_name = customer_data.get("last_name", "")

        # Get order statistics from Shopify data
        total_spent = float(customer_data.get("total_spent", 0))
        orders_count = int(customer_data.get("orders_count", 0))

        # Update or create customer profile
        customer_profile, created = CustomerProfile.objects.update_or_create(
            shop=shop,
            shopify_customer_id=customer_id,
            defaults={
                "email": email,
                "first_name": first_name,
                "last_name": last_name,
                "total_spent": total_spent,
                "total_orders": orders_count,
            },
        )

        # Calculate customer segment using behavior service
        behavior_service.calculate_customer_segment(customer_profile)

        if created:
            logger.debug(f"Created new customer profile: {email}")
        else:
            logger.debug(f"Updated customer profile: {email}")

    except Exception as e:
        customer_email = customer_data.get("email", "unknown")
        logger.error(f"Error syncing customer {customer_email}: {e}")


@shared_task(name="store.tasks.sync_tasks.sync_all_shops_data")
def sync_all_shops_data():
    """Sync data for all active shops."""
    shops = Shop.objects.filter(is_active=True)

    for shop in shops:
        sync_shop_data.delay(shop.id)

    logger.info(f"Queued sync for {shops.count()} shops")


@shared_task(name="store.tasks.sync_tasks.sync_shop_orders", bind=True, max_retries=3)
def sync_shop_orders(self, shop_id: int, limit: int = 250, force_full: bool = False):
    """
    Sync orders from Shopify for a shop using GraphQL with pagination
    and incremental sync.

    - Uses GraphQL Admin API (REST orders.json is deprecated).
    - Implements cursor-based pagination to fetch ALL orders.
    - Supports incremental sync via shop.last_sync_at.
    - Fetches ALL orders (including test orders) and marks them with is_test field.
    - Uses update_or_create (via process_order_graphql) for idempotency.
    - Handles cancellations and refunds.

    Args:
        shop_id: Shop ID
        limit: Batch size per GraphQL request (max 250)
        force_full: If True, ignores last_sync_at and fetches ALL orders (default: False)
    """
    try:
        shop = Shop.objects.get(id=shop_id, is_active=True)

        try:
            access_token = shop.get_access_token()
        except Exception as decrypt_error:
            logger.error(
                f"Failed to decrypt access token for shop {shop.shopify_domain}. "
                f"Error: {decrypt_error}"
            )
            raise

        api = ShopifyAPIService(
            shop_domain=shop.shopify_domain,
            access_token=access_token,
            use_graphql=True,
        )

        if not api.use_graphql:
            logger.error(
                f"GraphQL not available for shop {shop.shopify_domain}. "
                "Cannot sync orders without GraphQL support."
            )
            return

        # Build incremental sync query: fetch ALL orders (including test)
        # The is_test field will be set in CustomerPurchaseHistory for filtering
        query_parts = []
        if shop.last_sync_at and not force_full:
            # Fetch orders updated since last sync to catch status changes too
            updated_since = shop.last_sync_at.strftime("%Y-%m-%dT%H:%M:%SZ")
            query_parts.append(f"updated_at:>{updated_since}")
            logger.info(f"Incremental sync for {shop.shopify_domain} since {updated_since}")
        elif force_full:
            logger.info(f"FORCE FULL SYNC for {shop.shopify_domain} - ignoring last_sync_at")
        else:
            logger.info(f"Full sync for {shop.shopify_domain} (no last_sync_at)")

        search_query = " AND ".join(query_parts) if query_parts else ""

        # Fetch all matching orders with full pagination
        orders = api.get_orders_graphql_paginated(
            batch_size=min(limit, 250),
            query=search_query,
        )

        behavior_service = CustomerBehaviorService(shop)
        synced_count = 0
        error_count = 0

        for order_data in orders:
            # Process ALL orders (test and real)
            # The is_test field in CustomerPurchaseHistory will track test orders
            # Wrapped in try/except so a single bad order does not abort the
            # entire sync — remaining orders are still processed.
            try:
                behavior_service.process_order_graphql(order_data)
                synced_count += 1
            except Exception as order_exc:
                error_count += 1
                logger.error(
                    f"Failed to process order {order_data.get('name', order_data.get('id', '?'))} "
                    f"for shop {shop.shopify_domain}: {order_exc}",
                    exc_info=True,
                )

        logger.info(
            f"Synced {synced_count} orders for shop: {shop.shopify_domain} "
            f"({error_count} errors)"
        )

        # Update sync timestamp AFTER orders are actually fetched and processed.
        # This ensures incremental sync doesn't miss orders due to race conditions.
        shop.update_sync_timestamp()

        # Recompute product sales metrics from all valid persisted orders.
        # Deterministic reset-and-recompute: idempotent, safe to run repeatedly.
        # If this raises, Celery retries the entire task — metrics must not
        # silently fall out of sync with order history.
        metrics_summary = ProductSalesMetricsService.recompute_for_shop(shop)
        logger.info(
            f"Product metrics recomputed for shop: {shop.shopify_domain} — "
            f"orders_scanned={metrics_summary['orders_scanned']}, "
            f"products_updated={metrics_summary['products_updated']}, "
            f"total_revenue={metrics_summary['total_revenue']}"
        )

    except Shop.DoesNotExist:
        logger.error(f"Shop not found: {shop_id}")
    except ValidationError as e:
        error_msg = str(e)
        # Stop retrying on access-denied / scope errors — retrying won't help.
        if any(phrase in error_msg.lower() for phrase in [
            "access denied",
            "read_customers",
            "protected customer data",
            "403",
        ]):
            logger.error(
                f"❌ ACCESS / SCOPE ERROR syncing orders for shop {shop_id}: {error_msg}\n"
                f"This is likely a missing scope issue. Stopping retries."
            )
            return
        logger.error(f"Error syncing orders for shop {shop_id}: {e}", exc_info=True)
        raise self.retry(exc=e, countdown=60 * (self.request.retries + 1))
    except Exception as e:
        error_msg = str(e)
        # Defensive: also catch access-denied in generic exceptions
        if any(phrase in error_msg.lower() for phrase in [
            "access denied",
            "read_customers",
            "protected customer data",
        ]):
            logger.error(
                f"❌ ACCESS / SCOPE ERROR syncing orders for shop {shop_id}: {error_msg}\n"
                f"Stopping retries to avoid poisoning the pipeline."
            )
            return
        logger.error(f"Error syncing orders for shop {shop_id}: {e}", exc_info=True)
        raise self.retry(exc=e, countdown=60 * (self.request.retries + 1))
