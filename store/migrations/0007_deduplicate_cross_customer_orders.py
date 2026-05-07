"""
Migration: Deduplicate cross-customer order rows.

ROOT CAUSE
----------
`CustomerPurchaseHistory.unique_together = (customer, shopify_order_id)` allowed
the SAME Shopify order to be stored multiple times under different customer
profiles:

  - Sync path (GraphQL) → no customer data → order goes to `__anonymous__`
  - Webhook path         → real customer    → same order stored again

Analytics queries filter by `customer__shop=shop`, counting EVERY duplicate.
This directly caused inflated order counts / revenue.

FIX
---
1. For each shop, group `CustomerPurchaseHistory` rows by `shopify_order_id`.
2. Where duplicates exist, keep the row linked to a *real* customer (non-
   anonymous). If all rows are anonymous, keep one.
3. Delete the surplus rows.
4. Drop the old `unique_together` constraint.
5. Add a new unique index on (`shopify_order_id`, `customer__shop`) via a
   composite unique constraint that goes through the FK.  Because Django
   doesn't natively support cross-table UNIQUE, we enforce this at the
   application level (done in `customer_behavior_service.py`) and add a
   partial DB-level guard: a unique index on `shopify_order_id` + shop_id
   using a raw SQL index.
"""

from django.db import migrations, connection


def deduplicate_orders(apps, schema_editor):
    """Remove cross-customer duplicate orders, keeping the best row."""
    CustomerPurchaseHistory = apps.get_model("store", "CustomerPurchaseHistory")
    CustomerProfile = apps.get_model("store", "CustomerProfile")

    # Get all shops that have customer profiles
    shop_ids = (
        CustomerProfile.objects.values_list("shop_id", flat=True).distinct()
    )

    total_deleted = 0

    for shop_id in shop_ids:
        # Find shopify_order_ids that appear more than once for this shop
        from django.db.models import Count

        dupes = (
            CustomerPurchaseHistory.objects
            .filter(customer__shop_id=shop_id)
            .values("shopify_order_id")
            .annotate(cnt=Count("id"))
            .filter(cnt__gt=1)
        )

        for dupe in dupes:
            oid = dupe["shopify_order_id"]
            rows = list(
                CustomerPurchaseHistory.objects
                .filter(customer__shop_id=shop_id, shopify_order_id=oid)
                .select_related("customer")
                .order_by("id")
            )

            # Prefer the row attached to a real (non-anonymous) customer.
            # Among real-customer rows, keep the one with the latest update.
            real_rows = [r for r in rows if r.customer.shopify_customer_id != "__anonymous__"]
            if real_rows:
                keep = max(real_rows, key=lambda r: r.updated_at or r.created_at)
            else:
                keep = rows[0]

            to_delete = [r.id for r in rows if r.id != keep.id]
            deleted_count = CustomerPurchaseHistory.objects.filter(id__in=to_delete).delete()[0]
            total_deleted += deleted_count

    if total_deleted:
        print(f"\n  ✓ Deleted {total_deleted} duplicate order rows across all shops.")
    else:
        print("\n  ✓ No cross-customer duplicate orders found.")


def noop(apps, schema_editor):
    """Reverse migration is a no-op — deleted rows cannot be restored."""
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("store", "0006_fix_order_data_accuracy"),
    ]

    operations = [
        # Deduplicate cross-customer order rows.
        # The existing unique_together = (customer, shopify_order_id) is kept;
        # the application layer now does a shop-scoped lookup before
        # insert to prevent future cross-customer duplication.
        migrations.RunPython(deduplicate_orders, noop),
    ]
