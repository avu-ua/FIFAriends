from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_user_language"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="bet_reminders_enabled",
            field=models.BooleanField(default=True),
        ),
    ]
