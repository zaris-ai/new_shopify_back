"""Store Celery tasks."""

from .sync_tasks import (
    sync_shop_data,
    sync_products,
    sync_customers,
    sync_all_shops_data,
    sync_shop_orders,
)

__all__ = [
    "sync_shop_data",
    "sync_products",
    "sync_customers",
    "sync_all_shops_data",
    "sync_shop_orders",
]
