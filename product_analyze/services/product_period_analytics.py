"""
Canonical period-aware product analytics service.

All product metrics that appear under a time-range selector (7d / 30d / 90d)
MUST be computed from order line items within that window, NOT from cumulative
ProductSnapshot fields.

This service aggregates product-level revenue, units, and order counts from
CustomerPurchaseHistory.products_purchased for a given shop and date range,
then enriches with static catalog data from ProductSnapshot.
"""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from store.models import Shop, ProductSnapshot, CustomerPurchaseHistory


def aggregate_product_metrics(shop, start_date, end_date):
    """
    Aggregate product-level metrics from order line items within [start_date, end_date].

    Returns a dict keyed by shopify_product_id:
        {
            'product_id': str,
            'title': str,
            'units_sold': int,
            'revenue': float,
            'order_count': int,
        }

    Only includes products that had at least one sale in the period.
    """
    orders = CustomerPurchaseHistory.objects.filter(
        customer__shop=shop,
        order_date__gte=start_date,
        order_date__lte=end_date,
        is_cancelled=False,
        is_refunded=False,
    )

    product_map = defaultdict(lambda: {
        'product_id': '',
        'title': '',
        'units_sold': 0,
        'revenue': 0.0,
        'order_ids': set(),
    })

    for order in orders:
        for item in (order.products_purchased or []):
            pid = str(item.get('id', 'unknown'))
            title = item.get('title', 'Unknown')
            qty = int(item.get('quantity', 1))
            price = float(item.get('price', 0))
            line_total = qty * price

            entry = product_map[pid]
            entry['product_id'] = pid
            entry['title'] = title
            entry['units_sold'] += qty
            entry['revenue'] += line_total
            entry['order_ids'].add(order.shopify_order_id)

    # Convert to list with order_count
    result = {}
    for pid, data in product_map.items():
        result[pid] = {
            'product_id': data['product_id'],
            'title': data['title'],
            'units_sold': data['units_sold'],
            'revenue': round(data['revenue'], 2),
            'order_count': len(data['order_ids']),
        }

    return result


def get_period_product_analytics(shop, start_date, end_date):
    """
    Full product analytics for a period: merges order-line-item aggregates
    with static catalog data from ProductSnapshot.

    Returns a list of dicts sorted by revenue descending, each containing:
        - product_id, title, units_sold, revenue, order_count  (from orders)
        - price, vendor, product_type, views_count, add_to_cart_count  (from catalog)
    """
    period_metrics = aggregate_product_metrics(shop, start_date, end_date)

    # Build a lookup of catalog data for all active products
    catalog = {}
    for ps in ProductSnapshot.objects.filter(shop=shop, status__iexact='active'):
        catalog[ps.shopify_product_id] = ps

    products = []
    for pid, metrics in period_metrics.items():
        ps = catalog.get(pid)
        products.append({
            'product_id': pid,
            'title': metrics['title'],
            'units_sold': metrics['units_sold'],
            'revenue': metrics['revenue'],
            'order_count': metrics['order_count'],
            # Catalog data (static, not period-dependent)
            'price': float(ps.price) if ps else 0.0,
            'vendor': ps.vendor if ps else '',
            'product_type': ps.product_type if ps else '',
            'views_count': ps.views_count if ps else 0,
            'add_to_cart_count': ps.add_to_cart_count if ps else 0,
        })

    # Sort by revenue descending
    products.sort(key=lambda x: x['revenue'], reverse=True)
    return products


def get_all_active_products_with_period_metrics(shop, start_date, end_date):
    """
    Returns ALL active products with period metrics merged in.
    Products with no sales in the period get units_sold=0, revenue=0.

    Used by views that need to classify ALL products (e.g., performance, tiers)
    including those with zero sales in the window.
    """
    period_metrics = aggregate_product_metrics(shop, start_date, end_date)

    products = []
    for ps in ProductSnapshot.objects.filter(shop=shop, status__iexact='active'):
        pid = ps.shopify_product_id
        metrics = period_metrics.get(pid, {})
        products.append({
            'product_id': pid,
            'title': ps.title,
            'units_sold': metrics.get('units_sold', 0),
            'revenue': metrics.get('revenue', 0.0),
            'order_count': metrics.get('order_count', 0),
            'price': float(ps.price),
            'vendor': ps.vendor or '',
            'product_type': ps.product_type or '',
            'views_count': ps.views_count,
            'add_to_cart_count': ps.add_to_cart_count,
            'published_at': ps.published_at,
            'inventory_quantity': ps.inventory_quantity,
        })

    # Sort by revenue descending
    products.sort(key=lambda x: x['revenue'], reverse=True)
    return products


def parse_date_range(request, default_days=29):
    """
    Parse start_date / end_date from request query params.
    Falls back to (now - default_days, now) with end-of-day on end_date.
    Returns (start_date, end_date) as timezone-aware datetimes.
    """
    from datetime import datetime

    now = timezone.now()

    start_str = request.query_params.get('start_date')
    end_str = request.query_params.get('end_date')

    if start_str:
        try:
            start_date = timezone.make_aware(
                datetime.strptime(start_str, '%Y-%m-%d')
            )
        except (ValueError, TypeError):
            start_date = now - timedelta(days=default_days)
    else:
        start_date = now - timedelta(days=default_days)

    if end_str:
        try:
            end_date = timezone.make_aware(
                datetime.strptime(end_str, '%Y-%m-%d')
            ).replace(hour=23, minute=59, second=59)
        except (ValueError, TypeError):
            end_date = now
    else:
        end_date = now

    return start_date, end_date
