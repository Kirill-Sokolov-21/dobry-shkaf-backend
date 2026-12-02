from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('listings', '0005_migrate_category_data'),
    ]

    operations = [
        migrations.AddConstraint(
            model_name='category',
            constraint=models.UniqueConstraint(fields=('parent', 'name'), name='category_name_unique_in_parent'),
        ),
        migrations.AddConstraint(
            model_name='category',
            constraint=models.CheckConstraint(condition=models.Q(('parent__isnull', False), ('slug__isnull', False), _connector='OR'), name='top_category_has_slug'),
        ),
    ]
