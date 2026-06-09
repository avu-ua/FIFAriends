from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("tournament", "0002_bet"),
    ]

    operations = [
        migrations.CreateModel(
            name="CompetitionRefreshAttempt",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("started_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "source",
                    models.CharField(default="scheduled", max_length=20),
                ),
            ],
            options={
                "ordering": ["-started_at"],
            },
        ),
    ]
