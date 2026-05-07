"""
URL configuration for webhook app.
"""

from django.urls import path
from . import views

app_name = "webhook"

# urlpatterns = [
    
#     # GDPR mandatory webhooks (required for Shopify App Store)
#     # Each URL passes the topic to the view through kwargs
#     path("gdpr/customers/data_request/", views.GDPRWebhookView.as_view(), 
#          kwargs={"topic": "customers_data_request"}, name="gdpr_data_request"),
#     path("gdpr/customers/redact/", views.GDPRWebhookView.as_view(), 
#          kwargs={"topic": "customers_redact"}, name="gdpr_customer_redact"),
#     path("gdpr/shop/redact/", views.GDPRWebhookView.as_view(), 
#          kwargs={"topic": "shop_redact"}, name="gdpr_shop_redact"),

#      # Standard webhook handler for Shopify webhooks
#     path("<str:topic>/", views.WebhookHandlerView.as_view(), name="webhook_handler"),
# ]
urlpatterns = [
    # GDPR webhooks - with and without trailing slash
    path("gdpr/customers/data_request", views.GDPRWebhookView.as_view(), 
         kwargs={"topic": "customers_data_request"}, name="gdpr_data_request_no_slash"),
    path("gdpr/customers/data_request/", views.GDPRWebhookView.as_view(), 
         kwargs={"topic": "customers_data_request"}, name="gdpr_data_request"),
    
    path("gdpr/customers/redact", views.GDPRWebhookView.as_view(), 
         kwargs={"topic": "customers_redact"}, name="gdpr_customer_redact_no_slash"),
    path("gdpr/customers/redact/", views.GDPRWebhookView.as_view(), 
         kwargs={"topic": "customers_redact"}, name="gdpr_customer_redact"),
    
    path("gdpr/shop/redact", views.GDPRWebhookView.as_view(), 
         kwargs={"topic": "shop_redact"}, name="gdpr_shop_redact_no_slash"),
    path("gdpr/shop/redact/", views.GDPRWebhookView.as_view(), 
         kwargs={"topic": "shop_redact"}, name="gdpr_shop_redact"),
    
     # Standard webhook handler - accept topics that may include slashes
     path("<path:topic>", views.WebhookHandlerView.as_view(), name="webhook_handler_no_slash"),
     path("<path:topic>/", views.WebhookHandlerView.as_view(), name="webhook_handler"),
]
