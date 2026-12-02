from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('exchanges', '0003_reserved_to_in_progress'),
    ]

    operations = [
        migrations.AddConstraint(
            model_name='exchange',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'in_progress')), fields=('listing', 'receiver'), name='one_open_exchange_per_listing_receiver'),
        ),
    ]
