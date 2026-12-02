"""Данные: один формат обмена → список форматов. Отдельно от изменения схемы (см. listings 0005)."""
from django.db import migrations


def copy_exchange_format(apps, schema_editor):
    Point = apps.get_model("points", "Point")
    for point in Point.objects.all():
        point.exchange_formats = [point.exchange_format] if point.exchange_format else []
        point.save(update_fields=["exchange_formats"])


class Migration(migrations.Migration):

    dependencies = [
        ('points', '0002_remove_point_exchange_format_point_city_and_more'),
    ]

    operations = [migrations.RunPython(copy_exchange_format, migrations.RunPython.noop)]
