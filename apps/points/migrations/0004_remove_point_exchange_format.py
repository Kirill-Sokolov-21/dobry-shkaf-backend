from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('points', '0003_copy_exchange_format'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='point',
            name='exchange_format',
        ),
    ]
