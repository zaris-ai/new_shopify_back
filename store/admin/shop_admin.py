"""
Admin configuration for core models.
"""

from django.contrib import admin
from ..models import Shop


class ShopAdmin(admin.ModelAdmin):
    """Admin interface for Shop model."""

    list_display = [
        "shopify_domain",
        "is_active",
        "plan",
        "installed_at",
        "last_sync_at",
    ]
    list_filter = ["is_active", "plan", "installed_at"]
    search_fields = ["shopify_domain"]
    readonly_fields = ["installed_at", "created_at", "updated_at"]

    fieldsets = (
        ("Shop Information", {"fields": ("shopify_domain", "is_active", "plan")}),
        (
            "Settings",
            {
                "fields": (
                    "settings",
                    "access_token",
                )
            },
        ),
        (
            "Sync Information",
            {"fields": ("last_sync_at", "installed_at", "created_at", "updated_at")},
        ),
    )


admin.site.register(Shop, ShopAdmin)
