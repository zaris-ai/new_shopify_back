"""
Product analytics service layer.

Canonical aggregation for period-aware product analytics lives in
product_period_analytics.py.  All views that show time-ranged product
metrics MUST use these functions rather than cumulative ProductSnapshot
fields.
"""

from .product_period_analytics import (
    aggregate_product_metrics,
    get_period_product_analytics,
    get_all_active_products_with_period_metrics,
    parse_date_range,
)

__all__ = [
    "aggregate_product_metrics",
    "get_period_product_analytics",
    "get_all_active_products_with_period_metrics",
    "parse_date_range",
]
