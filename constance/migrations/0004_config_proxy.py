from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("constance", "0003_drop_pickle")]

    operations = [
        migrations.CreateModel(
            name="Config",
            fields=[],
            options={
                "verbose_name_plural": "config",
                "proxy": True,
                "default_permissions": (),
            },
            bases=("constance.constance",),
        ),
    ]
