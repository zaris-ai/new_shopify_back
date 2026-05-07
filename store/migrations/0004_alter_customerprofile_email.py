# Generated migration to make customer email optional

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('store', '0003_customerprofile_customerpurchasehistory_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='customerprofile',
            name='email',
            field=models.EmailField(
                blank=True, 
                db_index=True, 
                help_text='Customer email address (optional - some customers may not have email)',
                max_length=254, 
                null=True
            ),
        ),
    ]
