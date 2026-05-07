"""
Analytics API views using existing models.

NOTE (PCD compliance – MVP):
  SalesFunnelView, AbandonedCartsView and ChannelAttributionView are kept in
  sales_views.py but NOT exported here because they depend on CustomerSession /
  PixelEvent (web pixel / read_customer_events scope).  Re-export after PCD
  approval.
"""

from .sales_views import (
    SalesTrendsView,
)

from .dashboard_views import DashboardOverviewView

__all__ = [
    # Sales (order-data only)
    "SalesTrendsView",
    # Dashboard
    "DashboardOverviewView",
]
