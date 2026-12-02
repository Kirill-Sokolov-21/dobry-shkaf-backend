"""Данные: открытые брони становятся обменами «в процессе». Отдельно от схемы (см. listings 0005)."""
from django.db import migrations


def forward(apps, schema_editor):
    apps.get_model("exchanges", "Exchange").objects.filter(status="reserved").update(status="in_progress")


class Migration(migrations.Migration):

    dependencies = [
        ('exchanges', '0002_remove_exchange_one_open_exchange_per_listing_and_more'),
    ]

    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
