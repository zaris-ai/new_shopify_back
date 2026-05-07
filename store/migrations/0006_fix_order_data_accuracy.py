"""
Migration to fix order data accuracy issues that caused Shopify review rejection.

Changes:
1. Add unique constraint on (customer, shopify_order_id) to prevent duplicate orders.
2. Add financial_status field to track PAID/REFUNDED/PARTIALLY_REFUNDED.
3. Add currency field to track order currency.
4. Clean up existing duplicate records (keep the most recently updated one).
"""

from django.db import migrations, models


def deduplicate_purchase_history(apps, schema_editor):
    """
    Remove duplicate CustomerPurchaseHistory records before adding unique constraint.
    For each (customer_id, shopify_order_id) group with duplicates, keep only the
    record with the latest updated_at timestamp.
    """
    CustomerPurchaseHistory = apps.get_model("store", "CustomerPurchaseHistory")
    
    # Find all duplicates
    from django.db.models import Count, Max
    
    duplicates = (
        CustomerPurchaseHistory.objects
        .values("customer_id", "shopify_order_id")
        .annotate(count=Count("id"), max_updated=Max("updated_at"))
        .filter(count__gt=1)
    )
    
    deleted_total = 0
    for dup in duplicates:
        # Keep the most recently updated record, delete the rest
        records = CustomerPurchaseHistory.objects.filter(
            customer_id=dup["customer_id"],
            shopify_order_id=dup["shopify_order_id"],
        ).order_by("-updated_at")
        
        # Keep the first (most recent), delete the rest
        ids_to_keep = [records.first().id]
        deleted_count, _ = records.exclude(id__in=ids_to_keep).delete()
        deleted_total += deleted_count
    
    if deleted_total > 0:
        print(f"  Removed {deleted_total} duplicate purchase history records")


def noop(apps, schema_editor):
    """No-op reverse migration."""
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("store", "0005_normalize_product_status"),
    ]

    operations = [
        # Step 1: Add new fields
        migrations.AddField(
            model_name="customerpurchasehistory",
            name="financial_status",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Shopify financial status",
                max_length=50,
            ),
        ),
        migrations.AddField(
            model_name="customerpurchasehistory",
            name="currency",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Order currency code",
                max_length=10,
            ),
        ),
        # Step 2: Remove duplicates before adding unique constraint
        migrations.RunPython(deduplicate_purchase_history, noop),
        # Step 3: Add unique constraint to prevent future duplicates
        migrations.AlterUniqueTogether(
            name="customerpurchasehistory",
            unique_together={("customer", "shopify_order_id")},
        ),
    ]
