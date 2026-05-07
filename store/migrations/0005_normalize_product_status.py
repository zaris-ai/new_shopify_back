# Migration to normalize product status to lowercase

from django.db import migrations


def normalize_product_status(apps, schema_editor):
    """Convert all product status values to lowercase"""
    ProductSnapshot = apps.get_model('store', 'ProductSnapshot')
    
    # Update all products with uppercase status
    products = ProductSnapshot.objects.all()
    for product in products:
        if product.status:
            product.status = product.status.lower()
            product.save(update_fields=['status'])


class Migration(migrations.Migration):

    dependencies = [
        ('store', '0004_alter_customerprofile_email'),
    ]

    operations = [
        migrations.RunPython(normalize_product_status, migrations.RunPython.noop),
    ]
