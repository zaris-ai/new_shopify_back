"""
Migration: Add is_test field to CustomerPurchaseHistory

PURPOSE
-------
Track test orders separately from real orders for accurate analytics.
All orders (including test orders) are now persisted but marked with is_test=True.

CHANGES
-------
1. Add is_test BooleanField with default=False and db_index=True
2. Add index on (customer, is_test) for efficient filtering

This allows queries to easily filter test orders:
    CustomerPurchaseHistory.objects.filter(is_test=False)  # Real orders only
    CustomerPurchaseHistory.objects.filter(is_test=True)   # Test orders only
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("store", "0007_deduplicate_cross_customer_orders"),
    ]

    operations = [
        # Add is_test field to CustomerPurchaseHistory
        migrations.AddField(
            model_name="customerpurchasehistory",
            name="is_test",
            field=models.BooleanField(
                default=False,
                db_index=True,
                help_text="Test order flag (should be filtered out in analytics)",
            ),
        ),
        # Add index for efficient filtering of test orders by customer
        migrations.AddIndex(
            model_name="customerpurchasehistory",
            index=models.Index(
                fields=["customer", "is_test"],
                name="purchase_cust_test_idx",
            ),
        ),
    ]
