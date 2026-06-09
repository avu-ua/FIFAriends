from django.db import migrations, models


def replace_russian_with_english(apps, schema_editor):
    user_model = apps.get_model("accounts", "User")
    user_model.objects.filter(language="ru").update(language="en")


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_user_language"),
    ]

    operations = [
        migrations.RunPython(
            replace_russian_with_english,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="user",
            name="language",
            field=models.CharField(
                choices=[("en", "English"), ("uk", "Ukrainian")],
                default="en",
                max_length=2,
            ),
        ),
    ]
