"""
Main URL configuration for Shopify Smart Offers App.
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import RedirectView
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)
from common.views import PrivacyPolicyView, TermsOfServiceView, SupportView

urlpatterns = [
    # Root URL redirects to admin for development, or frontend in production
    path(
        "",
        RedirectView.as_view(
            url="/admin/" if settings.DEBUG else settings.APP_URL, permanent=False
        ),
    ),
    path("admin/", admin.site.urls),
    path("api/store/", include("store.urls")),
    path("api/webhooks/", include("webhook.urls")),
    # Analytics APIs
    path("api/analytics/store/", include("store_analyze.urls")),
    path("api/analytics/product/", include("product_analyze.urls")),
    # Customer analytics DISABLED for MVP — depends on read_customers,
    # read_customer_events scopes (PCD) and web pixel PII.
    # Re-enable after PCD approval:
    # path("api/analytics/customer/", include("customer_analyze.urls")),
    # API Documentation
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    
    # Legal pages (required for Shopify App Store)
    path("privacy-policy", PrivacyPolicyView.as_view(), name="privacy-policy"),
    path("privacy-policy/", PrivacyPolicyView.as_view(), name="privacy-policy-slash"),
    path("terms-of-service", TermsOfServiceView.as_view(), name="terms-of-service"),
    path("terms-of-service/", TermsOfServiceView.as_view(), name="terms-of-service-slash"),
    path("support", SupportView.as_view(), name="support"),
    path("support/", SupportView.as_view(), name="support-slash"),
]

# Serve media files (WhiteNoise handles static files automatically)
if hasattr(settings, "MEDIA_ROOT"):
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
