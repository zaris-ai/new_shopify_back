"""
Customer analytics views.
"""

from .customer_views import CustomerViewSet
from .analytics_views import OrderAnalyticsView
from .recommendation_views import (
    ProductRecommendationView,
    CrossSellView,
    TrendingProductsView,
    ReplenishmentView,
)
from .customer_analytics_views import (
    CustomerSegmentsView,
    PersonaAnalysisView,
    RetentionAnalysisView,
    CLVAnalysisView,
)

__all__ = [
    "CustomerViewSet",
    "OrderAnalyticsView",
    "ProductRecommendationView",
    "CrossSellView",
    "TrendingProductsView",
    "ReplenishmentView",
    "CustomerSegmentsView",
    "PersonaAnalysisView",
    "RetentionAnalysisView",
    "CLVAnalysisView",
]
