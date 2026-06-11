from django.db import models
from django.conf import settings

from accounts.crypto import decrypt, encrypt


class CompetitionSnapshot(models.Model):
    key = models.CharField(max_length=50, unique=True)
    payload = models.JSONField(default=dict)
    fetched_at = models.DateTimeField(null=True, blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    refresh_started_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    def __str__(self):
        return self.key


class CompetitionRefreshAttempt(models.Model):
    started_at = models.DateTimeField(auto_now_add=True, db_index=True)
    source = models.CharField(max_length=20, default="scheduled")

    class Meta:
        ordering = ["-started_at"]


class Bet(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="bets",
    )
    match_id = models.PositiveBigIntegerField()
    encrypted_prediction = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "match_id"],
                name="unique_user_match_bet",
            )
        ]

    @property
    def prediction(self):
        value = decrypt(self.encrypted_prediction)
        if ":" not in value:
            return None
        home, away = value.split(":", 1)
        if not home.isdigit() or not away.isdigit():
            return None
        return int(home), int(away)

    @prediction.setter
    def prediction(self, value):
        home, away = value
        self.encrypted_prediction = encrypt(f"{home}:{away}")

    def __str__(self):
        return f"Bet {self.pk or 'new'}"


class BetReminder(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="bet_reminders",
    )
    match_id = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "match_id"],
                name="unique_user_match_bet_reminder",
            )
        ]

    def __str__(self):
        return f"Bet reminder {self.pk or 'new'}"
