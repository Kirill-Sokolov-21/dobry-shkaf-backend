"""Стартовые категории с типовым весом из docs/Algoritm_ekoeffekta.docx (таблица 2)."""
from decimal import Decimal

from django.db import migrations

CATEGORIES = [
    ("Футболка, рубашка", Decimal("0.250")),
    ("Джинсы, брюки", Decimal("0.700")),
    ("Свитер, кофта", Decimal("0.500")),
    ("Платье, юбка", Decimal("0.400")),
    ("Куртка, пальто", Decimal("1.000")),
    ("Детская одежда", Decimal("0.300")),
    ("Детская верхняя одежда", Decimal("0.600")),
]


def seed(apps, schema_editor):
    Category = apps.get_model("listings", "Category")
    for name, weight in CATEGORIES:
        Category.objects.get_or_create(name=name, defaults={"typical_weight_kg": weight})


def unseed(apps, schema_editor):
    Category = apps.get_model("listings", "Category")
    Category.objects.filter(name__in=[name for name, _ in CATEGORIES], listings__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("listings", "0001_initial")]

    operations = [migrations.RunPython(seed, unseed)]
