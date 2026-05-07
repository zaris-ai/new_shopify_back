"""
Test Utilities - Helper functions for creating test data
"""

from decimal import Decimal
from django.utils import timezone
from datetime import timedelta
import random

from store.models import Shop, CustomerProfile, CustomerPurchaseHistory, ProductSnapshot
from customer_analyze.models import CustomerSession, ProductInteraction


def create_test_shop(domain="test-shop.myshopify.com", plan="pro", is_active=True):
    """
    Create a test shop with proper field names.

    Args:
        domain: Shop domain (e.g., 'test-shop.myshopify.com')
        plan: Subscription plan ('free', 'pro', 'enterprise')
        is_active: Whether shop is active

    Returns:
        Shop instance
    """
    return Shop.objects.create(
        shopify_domain=domain,
        access_token="test_token_encrypted",
        plan=plan,
        is_active=is_active,
    )


def create_test_customer(shop, customer_id, email, segment="new", **kwargs):
    """
    Create a test customer with default values.

    Args:
        shop: Shop instance
        customer_id: Shopify customer ID
        email: Customer email
        segment: Customer segment
        **kwargs: Additional customer fields

    Returns:
        CustomerProfile instance
    """
    defaults = {
        "first_name": "Test",
        "last_name": "Customer",
        "total_orders": 1,
        "total_spent": Decimal("100.00"),
        "average_order_value": Decimal("100.00"),
        "customer_segment": segment,
        "customer_lifetime_value": Decimal("100.00"),
        "first_order_date": timezone.now() - timedelta(days=30),
        "last_order_date": timezone.now() - timedelta(days=5),
    }
    defaults.update(kwargs)

    return CustomerProfile.objects.create(
        shop=shop, shopify_customer_id=customer_id, email=email, **defaults
    )


def create_test_order(customer, order_id, order_total=Decimal("100.00"), **kwargs):
    """
    Create a test order with default values.

    Args:
        customer: CustomerProfile instance
        order_id: Shopify order ID
        order_total: Order total amount
        **kwargs: Additional order fields

    Returns:
        CustomerPurchaseHistory instance
    """
    defaults = {
        "order_number": f"#{order_id}",
        "order_date": timezone.now() - timedelta(days=random.randint(1, 30)),
        "quantity": 1,
        "payment_status": "paid",
        "fulfillment_status": "fulfilled",
        "is_cancelled": False,
        "is_refunded": False,
    }
    defaults.update(kwargs)

    return CustomerPurchaseHistory.objects.create(
        customer=customer,
        shopify_order_id=order_id,
        order_total=order_total,
        **defaults,
    )


def create_test_product(shop, product_id, title, **kwargs):
    """
    Create a test product with default values.

    Args:
        shop: Shop instance
        product_id: Shopify product ID
        title: Product title
        **kwargs: Additional product fields

    Returns:
        ProductSnapshot instance
    """
    defaults = {
        "status": "active",
        "price": Decimal("99.99"),
        "inventory_quantity": 100,
        "category": "General",
        "views_count": 1000,
        "add_to_cart_count": 100,
        "purchase_count": 50,
        "revenue": Decimal("4999.50"),
    }
    defaults.update(kwargs)

    return ProductSnapshot.objects.create(
        shop=shop, shopify_product_id=product_id, title=title, **defaults
    )


def create_test_session(shop, session_id, **kwargs):
    """
    Create a test session with default values.

    Args:
        shop: Shop instance
        session_id: Session ID
        **kwargs: Additional session fields

    Returns:
        CustomerSession instance
    """
    defaults = {
        "started_at": timezone.now() - timedelta(hours=1),
        "last_activity": timezone.now(),
        "page_views": 5,
        "products_viewed": [],
        "cart_items": [],
        "total_cart_value": Decimal("0.00"),
        "abandoned_cart": False,
        "is_active": False,
    }
    defaults.update(kwargs)

    return CustomerSession.objects.create(shop=shop, session_id=session_id, **defaults)


def create_test_interaction(shop, product_id, title, **kwargs):
    """
    Create a test product interaction with default values.

    Args:
        shop: Shop instance
        product_id: Product ID
        title: Product title
        **kwargs: Additional interaction fields

    Returns:
        ProductInteraction instance
    """
    defaults = {
        "view_count": 500,
        "add_to_cart_count": 50,
        "purchase_count": 30,
        "view_to_cart_rate": 0.10,
        "cart_to_purchase_rate": 0.60,
        "overall_conversion_rate": 0.06,
        "frequently_bought_together": [],
    }
    defaults.update(kwargs)

    return ProductInteraction.objects.create(
        shop=shop, product_id=product_id, product_title=title, **defaults
    )
