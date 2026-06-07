from django.db import models


class CompetitionSnapshot(models.Model):
    key = models.CharField(max_length=50, unique=True)
    payload = models.JSONField(default=dict)
    fetched_at = models.DateTimeField(null=True, blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    refresh_started_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    def __str__(self):
        return self.key
