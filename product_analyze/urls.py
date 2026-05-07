"""
URL configuration for product analytics.
"""

from django.urls import path
from .views import (
    ProductSalesTrendsView,
    PriceAnalysisView,
    ProductPerformanceView,
    ProductTiersView,
    BundleAnalysisView,
    ProductConversionView,
)

app_name = "product_analyze"

urlpatterns = [
    # Product Analytics
    path(
        "products/sales-trends/",
        ProductSalesTrendsView.as_view(),
        name="product-sales-trends",
    ),
    path(
        "products/price-analysis/", PriceAnalysisView.as_view(), name="price-analysis"
    ),
    path(
        "products/performance/",
        ProductPerformanceView.as_view(),
        name="product-performance",
    ),
    path("products/tiers/", ProductTiersView.as_view(), name="product-tiers"),
    path("products/bundles/", BundleAnalysisView.as_view(), name="bundle-analysis"),
    path(
        "products/conversion/",
        ProductConversionView.as_view(),
        name="product-conversion",
    ),
]
