"""
Celery configuration for the Django project.
"""

import os
from celery import Celery
from celery.schedules import crontab

# Set the default Django settings module
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("shopify_backend")

# Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
# - namespace='CELERY' means all celery-related configuration keys
#   should have a `CELERY_` prefix.
app.config_from_object("django.conf:settings", namespace="CELERY")

# Load task modules from all registered Django apps.
app.autodiscover_tasks()

# ── Core scheduled jobs (always active) ──────────────────────────────────────
# These tasks power the active product surfaces and require no additional scopes.
_beat_schedule = {
    "sync-shop-data-daily": {
        "task": "store.tasks.sync_tasks.sync_all_shops_data",
        "schedule": crontab(hour=2, minute=0),  # Daily at 2 AM
    },
}

# ── Customer / pixel / bundle jobs (disabled by default) ─────────────────────
# These tasks depend on CustomerSession, PixelEvent, and ProductInteraction
# models which require the read_customer_events Shopify scope.
# They are disabled until Customer Analytics and Pixel Analytics surfaces are
# approved. Enable by setting ENABLE_CUSTOMER_ANALYTICS_TASKS=true in the
# environment.
from django.conf import settings  # noqa: E402

if getattr(settings, "ENABLE_CUSTOMER_ANALYTICS_TASKS", False):
    _beat_schedule.update(
        {
            "analyze-customer-segments-daily": {
                "task": "customer_analyze.tasks.customer_tasks.analyze_customer_segments",
                "schedule": crontab(hour=3, minute=0),
            },
            "identify-at-risk-customers-daily": {
                "task": "customer_analyze.tasks.customer_tasks.identify_at_risk_customers",
                "schedule": crontab(hour=4, minute=0),
            },
            "calculate-ltv-weekly": {
                "task": "customer_analyze.tasks.customer_tasks.calculate_customer_lifetime_values",
                "schedule": crontab(day_of_week=1, hour=1, minute=0),
            },
            "cleanup-sessions-hourly": {
                "task": "customer_analyze.tasks.customer_tasks.cleanup_inactive_sessions",
                "schedule": crontab(minute=0),
            },
            "aggregate-product-interactions-hourly": {
                "task": "customer_analyze.tasks.customer_tasks.aggregate_product_interactions",
                "schedule": crontab(minute=30),
            },
            "update-bundle-recommendations-every-6h": {
                "task": "customer_analyze.tasks.customer_tasks.update_bundle_recommendations",
                "schedule": crontab(minute=0, hour="*/6"),
            },
        }
    )

app.conf.beat_schedule = _beat_schedule

# Timezone configuration
app.conf.timezone = "UTC"


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    """Debug task to test Celery is working."""
    print(f"Request: {self.request!r}")
