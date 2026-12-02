"""Данные: категории как на фронтенде (с подкатегориями), 4 состояния вещи, без статуса reserved.

Перенос данных вынесен в отдельную миграцию без изменений схемы: Postgres не меняет
таблицу в той же транзакции, где после обновления строк остались отложенные проверки
внешних ключей.
"""
from decimal import Decimal

from django.db import migrations

# slug, название, типовой вес (кг) для экоэффекта, подкатегории: [(название, вес)]
# Вес — по docs/Algoritm_ekoeffekta.docx; для обуви, игрушек, книг и мебели коэффициентов нет.
CATEGORY_TREE = [
    ("children-clothes", "Детская одежда", Decimal("0.300"), [
        ("Детская одежда (0-2 года)", None),
        ("Детская одежда (2-6 лет)", None),
        ("Детская одежда (6-12 лет)", None),
    ]),
    ("adult-clothes", "Взрослая одежда", Decimal("0.500"), [
        ("Верхняя одежда", Decimal("1.000")),
        ("Платья", Decimal("0.400")),
        ("Штаны, брюки", Decimal("0.700")),
        ("Футболки", Decimal("0.250")),
        ("Шапки и шарфы", None),
    ]),
    ("shoes", "Обувь", None, [
        ("Взрослая обувь", None),
        ("Детская обувь", None),
        ("Спортивная обувь", None),
        ("Сезонная обувь", None),
    ]),
    ("toys", "Игрушки", None, [
        ("Развивающие игрушки и погремушки", None),
        ("Настольные игры и пазлы", None),
        ("Конструкторы, куклы и машинки", None),
        ("Крупногабаритные товары", None),
    ]),
    ("books", "Книги", None, []),
    ("furniture", "Мебель", None, []),
]

# Старая категория → (slug новой категории, подкатегория или None)
OLD_TO_NEW = {
    "Футболка, рубашка": ("adult-clothes", "Футболки"),
    "Джинсы, брюки": ("adult-clothes", "Штаны, брюки"),
    "Свитер, кофта": ("adult-clothes", None),
    "Платье, юбка": ("adult-clothes", "Платья"),
    "Куртка, пальто": ("adult-clothes", "Верхняя одежда"),
    "Детская одежда": ("children-clothes", None),
    "Детская верхняя одежда": ("children-clothes", None),
}


def forward(apps, schema_editor):
    Category = apps.get_model("listings", "Category")
    Listing = apps.get_model("listings", "Listing")
    Point = apps.get_model("points", "Point")
    IntakeItem = apps.get_model("warehouse", "IntakeItem")

    old = list(Category.objects.all())
    for category in old:  # освобождаем имена для новой структуры
        category.name = f"old:{category.pk}:{category.name}"
        category.save(update_fields=["name"])

    tops, subs = {}, {}
    for position, (slug, name, weight, children) in enumerate(CATEGORY_TREE):
        top = Category.objects.create(slug=slug, name=name, position=position, typical_weight_kg=weight)
        tops[slug] = top
        for sub_position, (sub_name, sub_weight) in enumerate(children):
            subs[(slug, sub_name)] = Category.objects.create(
                parent=top, name=sub_name, position=sub_position, typical_weight_kg=sub_weight
            )

    for category in old:
        original = category.name.split(":", 2)[2]
        slug, sub_name = OLD_TO_NEW.get(original, ("adult-clothes", None))
        top, sub = tops[slug], subs.get((slug, sub_name))
        Listing.objects.filter(category=category).update(category=top, subcategory=sub)
        IntakeItem.objects.filter(category=category).update(category=sub or top)
        for point in Point.objects.filter(accepted_categories=category):
            point.accepted_categories.remove(category)
            point.accepted_categories.add(top)
        category.delete()

    Listing.objects.filter(condition="new").update(condition="new-with-tag")
    Listing.objects.filter(status="reserved").update(status="active")


class Migration(migrations.Migration):

    dependencies = [
        ('listings', '0004_alter_category_options_category_parent_and_more'),
        ('points', '0001_initial'),
        ('warehouse', '0001_initial'),
    ]

    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
