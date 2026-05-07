"""
URL configuration for store analytics.

NOTE (PCD compliance – MVP):
  SalesFunnelView, AbandonedCartsView and ChannelAttributionView are disabled
  because they depend on CustomerSession / PixelEvent data collected via the
  web pixel extension, which requires read_customer_events scope.
  Re-enable after PCD approval.
"""

from django.urls import path
from .views import (
    # Sales Analytics – only trends (order-data only, no PCD dependency)
    SalesTrendsView,
    # Dashboard
    DashboardOverviewView,
)

app_name = "store_analyze"

urlpatterns = [
    # Dashboard Overview — canonical path
    path(
        "dashboard/overview/",
        DashboardOverviewView.as_view(),
        name="dashboard-overview",
    ),
    # Dashboard Overview — front-end convenience alias
    # The embedded app requests /analytics/store/overview/ (base is
    # /api/analytics/store/).  Keep both routes pointing at the same view
    # so the front-end works without a path change.
    path(
        "overview/",
        DashboardOverviewView.as_view(),
        name="overview",
    ),
    # Sales Analytics – order-data only (no session/pixel dependency)
    path("sales/trends/", SalesTrendsView.as_view(), name="sales-trends"),
    # ── Disabled for MVP (requires PCD / web pixel) ──────────────
    # path("sales/funnel/", SalesFunnelView.as_view(), name="sales-funnel"),
    # path("sales/abandoned-carts/", AbandonedCartsView.as_view(), name="abandoned-carts"),
    # path("sales/channels/", ChannelAttributionView.as_view(), name="channel-attribution"),
]
