from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="language",
            field=models.CharField(
                choices=[
                    ("en", "English"),
                    ("uk", "Ukrainian"),
                    ("ru", "Russian"),
                ],
                default="en",
                max_length=2,
            ),
        ),
    ]
