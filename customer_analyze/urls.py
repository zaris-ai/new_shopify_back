"""
URL configuration for customer analytics.
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    CustomerViewSet,
    OrderAnalyticsView,
    ProductRecommendationView,
    CrossSellView,
    TrendingProductsView,
    ReplenishmentView,
    CustomerSegmentsView,
    PersonaAnalysisView,
    RetentionAnalysisView,
    CLVAnalysisView,
)
from .views.pixel_views import (
    TrackPixelEventView,
    BundleRecommendationView,
    BundleInteractionView,
    ActiveSessionsView,
    HotProductsView,
    CartAbandonmentAnalyticsView,
    SessionAnalyticsView,
    ProductAffinityMatrixView,
    ConversionFunnelView,
    CustomerJourneyPathsView,
    LiveSegmentDistributionView,
)

app_name = "customer_analyze"

# Router for viewset
router = DefaultRouter()
router.register(r"customers", CustomerViewSet, basename="customer")

urlpatterns = [
    # ViewSet routes (includes /customers/, /customers/{id}/, /customers/segments/, etc.)
    path("", include(router.urls)),
    # Analytics
    path("orders/", OrderAnalyticsView.as_view(), name="order_analytics"),
    # Customer Analytics (Segmentation, Retention, CLV)
    path(
        "analytics/segments/", CustomerSegmentsView.as_view(), name="customer-segments"
    ),
    path(
        "analytics/persona-analysis/",
        PersonaAnalysisView.as_view(),
        name="persona-analysis",
    ),
    path(
        "analytics/retention/",
        RetentionAnalysisView.as_view(),
        name="retention-analysis",
    ),
    path("analytics/clv/", CLVAnalysisView.as_view(), name="clv-analysis"),
    # Recommendations
    path(
        "customers/<int:customer_id>/recommendations/",
        ProductRecommendationView.as_view(),
        name="product_recommendations",
    ),
    path(
        "customers/<int:customer_id>/cross-sell/",
        CrossSellView.as_view(),
        name="cross_sell",
    ),
    path(
        "customers/<int:customer_id>/trending/",
        TrendingProductsView.as_view(),
        name="trending_products",
    ),
    path(
        "customers/<int:customer_id>/replenishment/",
        ReplenishmentView.as_view(),
        name="replenishment",
    ),
    # Pixel Tracking
    path("pixel/track/", TrackPixelEventView.as_view(), name="track_pixel_event"),
    path(
        "pixel/bundle-recommendation/",
        BundleRecommendationView.as_view(),
        name="bundle_recommendation",
    ),
    path(
        "pixel/bundle-interaction/",
        BundleInteractionView.as_view(),
        name="bundle_interaction",
    ),
    path(
        "pixel/active-sessions/",
        ActiveSessionsView.as_view(),
        name="active_sessions",
    ),
    path("pixel/hot-products/", HotProductsView.as_view(), name="hot_products"),
    path(
        "pixel/cart-abandonment/",
        CartAbandonmentAnalyticsView.as_view(),
        name="cart_abandonment",
    ),
    path(
        "pixel/session-analytics/",
        SessionAnalyticsView.as_view(),
        name="session_analytics",
    ),
    path(
        "pixel/product-affinity/",
        ProductAffinityMatrixView.as_view(),
        name="product_affinity",
    ),
    path(
        "pixel/conversion-funnel/",
        ConversionFunnelView.as_view(),
        name="conversion_funnel",
    ),
    path(
        "pixel/journey-paths/",
        CustomerJourneyPathsView.as_view(),
        name="journey_paths",
    ),
    path(
        "pixel/segment-distribution/",
        LiveSegmentDistributionView.as_view(),
        name="segment_distribution",
    ),
]
