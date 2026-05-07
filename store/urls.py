"""
Store URLs - Authentication, Sync, and Webhook management endpoints.
"""

from django.urls import path
from .views import auth_views, sync_views, webhook_views

urlpatterns = [
    # Authentication endpoints with and without trailing slash
    path("install", auth_views.InstallView.as_view(), name="install"),
    path("install/", auth_views.InstallView.as_view(), name="install-slash"),
    path("callback", auth_views.CallbackView.as_view(), name="callback"),
    path("callback/", auth_views.CallbackView.as_view(), name="callback-slash"),
    path("verify", auth_views.VerifyView.as_view(), name="verify"),
    path("verify/", auth_views.VerifyView.as_view(), name="verify-slash"),
    # Public endpoint to check if shop is installed (for frontend OAuth flow)
    path("check-install", auth_views.CheckInstallationView.as_view(), name="check-install"),
    path("check-install/", auth_views.CheckInstallationView.as_view(), name="check-install-slash"),
    # Token exchange endpoint for frontend authentication
    path("token", auth_views.TokenExchangeView.as_view(), name="token"),
    path("token/", auth_views.TokenExchangeView.as_view(), name="token-slash"),
    # Data synchronization endpoint
    path("sync", sync_views.SyncShopDataView.as_view(), name="sync"),
    path("sync/", sync_views.SyncShopDataView.as_view(), name="sync-slash"),
    
    # Webhook management endpoints
    path("webhooks/status", webhook_views.WebhookStatusView.as_view(), name="webhooks-status"),
    path("webhooks/status/", webhook_views.WebhookStatusView.as_view(), name="webhooks-status-slash"),
    path("webhooks/list", webhook_views.WebhookListView.as_view(), name="webhooks-list"),
    path("webhooks/list/", webhook_views.WebhookListView.as_view(), name="webhooks-list-slash"),
    path("webhooks/register", webhook_views.RegisterWebhooksView.as_view(), name="webhooks-register"),
    path("webhooks/register/", webhook_views.RegisterWebhooksView.as_view(), name="webhooks-register-slash"),
    path("webhooks/<int:webhook_id>", webhook_views.DeleteWebhookView.as_view(), name="webhooks-delete"),
    path("webhooks/<int:webhook_id>/", webhook_views.DeleteWebhookView.as_view(), name="webhooks-delete-slash"),
]
