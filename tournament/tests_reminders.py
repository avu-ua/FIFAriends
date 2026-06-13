from datetime import datetime, timezone as datetime_timezone
from io import StringIO
from types import SimpleNamespace

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User

from .models import Bet, BetReminder
from .reminders import due_matches, send_bet_reminders


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="reminders@example.com",
    APP_BASE_URL="https://friends.example",
    FIELD_ENCRYPTION_KEY="L0d6_PkNlxxXRI2vS0FgfJKNRxQ4jKJss5cwaffVl_Q=",
    BLIND_INDEX_KEY="test-only-blind-index-key",
)
class BetReminderTests(TestCase):
    def create_user(self, email, nickname, **extra_fields):
        return User.objects.create_user(
            email,
            nickname,
            "WorldCup!2026",
            is_active=True,
            **extra_fields,
        )

    def payload(self, *utc_dates):
        return {
            "matches": [
                {
                    "id": index,
                    "utcDate": utc_date,
                    "status": "TIMED",
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "homeTeam": {
                        "id": index * 10,
                        "name": f"Home {index}",
                        "shortName": f"Home {index}",
                        "tla": f"H{index}",
                    },
                    "awayTeam": {
                        "id": index * 10 + 1,
                        "name": f"Away {index}",
                        "shortName": f"Away {index}",
                        "tla": f"A{index}",
                    },
                    "score": {
                        "winner": None,
                        "fullTime": {"home": None, "away": None},
                    },
                }
                for index, utc_date in enumerate(utc_dates, start=1)
            ]
        }

    def test_single_match_email_has_links_and_is_not_sent_twice(self):
        user = self.create_user(
            "one@example.com",
            "One",
            time_zone="America/New_York",
        )
        now = datetime(2026, 6, 11, 16, 15, tzinfo=datetime_timezone.utc)
        snapshot = SimpleNamespace(
            payload=self.payload("2026-06-11T18:00:00Z"),
        )

        result = send_bet_reminders(now=now, snapshot=snapshot)
        repeated = send_bet_reminders(now=now, snapshot=snapshot)

        self.assertEqual(result, {"emails_sent": 1, "matches_included": 1})
        self.assertEqual(repeated, {"emails_sent": 0, "matches_included": 0})
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(
            email.subject,
            "FIFAkumpels reminder: place your bet before kickoff",
        )
        self.assertIn("Hi One,", email.body)
        self.assertIn("Home 1 vs Away 1", email.body)
        self.assertIn("14:00 EDT", email.body)
        self.assertIn("13:30 EDT", email.body)
        self.assertIn("https://friends.example/open-biddings/", email.body)
        self.assertIn("You may opt out of email reminders in Settings:", email.body)
        self.assertIn("https://friends.example/accounts/settings/", email.body)
        self.assertIn(
            '<a href="https://friends.example/accounts/settings/">Settings</a>',
            email.alternatives[0].content,
        )
        self.assertTrue(
            BetReminder.objects.filter(
                user=user,
                match_id=1,
                sent_at__isnull=False,
            ).exists()
        )

    def test_two_matches_are_consolidated_and_existing_bet_is_excluded(self):
        user = self.create_user("two@example.com", "Two")
        other = self.create_user("other@example.com", "Other")
        bet = Bet(user=other, match_id=1)
        bet.prediction = (1, 0)
        bet.save()
        now = datetime(2026, 6, 11, 16, 15, tzinfo=datetime_timezone.utc)
        snapshot = SimpleNamespace(
            payload=self.payload(
                "2026-06-11T18:00:00Z",
                "2026-06-11T18:10:00Z",
            ),
        )

        result = send_bet_reminders(now=now, snapshot=snapshot)

        self.assertEqual(result, {"emails_sent": 2, "matches_included": 3})
        messages = {message.to[0]: message for message in mail.outbox}
        user_email = messages[user.email]
        self.assertEqual(
            user_email.subject,
            "FIFAkumpels reminder: place your bets before kickoff",
        )
        self.assertIn("Home 1 vs Away 1", user_email.body)
        self.assertIn("Home 2 vs Away 2", user_email.body)
        other_email = messages[other.email]
        self.assertNotIn("Home 1 vs Away 1", other_email.body)
        self.assertIn("Home 2 vs Away 2", other_email.body)

    def test_cancelled_bet_becomes_eligible_and_opted_out_user_is_skipped(self):
        user = self.create_user("cancelled@example.com", "Cancelled")
        opted_out = self.create_user(
            "off@example.com",
            "Off",
            bet_reminders_enabled=False,
        )
        bet = Bet(user=user, match_id=1)
        bet.prediction = (1, 0)
        bet.save()
        bet.delete()
        now = datetime(2026, 6, 11, 16, 15, tzinfo=datetime_timezone.utc)
        snapshot = SimpleNamespace(
            payload=self.payload("2026-06-11T18:00:00Z"),
        )

        result = send_bet_reminders(now=now, snapshot=snapshot)

        self.assertEqual(result, {"emails_sent": 1, "matches_included": 1})
        self.assertEqual(mail.outbox[0].to, [user.email])
        self.assertFalse(BetReminder.objects.filter(user=opted_out).exists())

    def test_overnight_matches_at_2300_and_1100_are_due_at_2100(self):
        before = datetime(2026, 6, 11, 18, 59, tzinfo=datetime_timezone.utc)
        at_nine = datetime(2026, 6, 11, 19, 0, tzinfo=datetime_timezone.utc)

        late_payload = self.payload("2026-06-11T21:00:00Z")
        morning_payload = self.payload("2026-06-12T09:00:00Z")

        self.assertEqual(due_matches(late_payload, before), [])
        self.assertEqual(due_matches(morning_payload, before), [])
        self.assertEqual(len(due_matches(late_payload, at_nine)), 1)
        self.assertEqual(len(due_matches(morning_payload, at_nine)), 1)

    def test_overnight_reminder_uses_each_users_selected_time_zone(self):
        zurich_user = self.create_user("zurich@example.com", "Zurich")
        pacific_user = self.create_user(
            "pacific@example.com",
            "Pacific",
            time_zone="Canada/Pacific",
        )
        snapshot = SimpleNamespace(
            payload=self.payload("2026-06-12T06:00:00Z"),
        )

        zurich_nine_pm = datetime(
            2026,
            6,
            11,
            19,
            0,
            tzinfo=datetime_timezone.utc,
        )
        result = send_bet_reminders(now=zurich_nine_pm, snapshot=snapshot)

        self.assertEqual(result, {"emails_sent": 1, "matches_included": 1})
        self.assertEqual(mail.outbox[0].to, [zurich_user.email])
        self.assertFalse(BetReminder.objects.filter(user=pacific_user).exists())

        pacific_nine_pm = datetime(
            2026,
            6,
            12,
            4,
            0,
            tzinfo=datetime_timezone.utc,
        )
        result = send_bet_reminders(now=pacific_nine_pm, snapshot=snapshot)

        self.assertEqual(result, {"emails_sent": 1, "matches_included": 1})
        self.assertEqual(mail.outbox[1].to, [pacific_user.email])

    def test_ukrainian_user_receives_ukrainian_email(self):
        user = self.create_user(
            "uk@example.com",
            "Гравець",
            language="uk",
        )
        now = datetime(2026, 6, 11, 16, 15, tzinfo=datetime_timezone.utc)
        snapshot = SimpleNamespace(
            payload=self.payload("2026-06-11T18:00:00Z"),
        )

        send_bet_reminders(now=now, snapshot=snapshot)

        email = mail.outbox[0]
        self.assertIn("нагадування", email.subject.lower())
        self.assertIn("Ви ще не зробили ставку", email.body)
        self.assertIn("Налаштуваннях", email.body)
        self.assertEqual(email.to, [user.email])

    def test_management_command_reports_result(self):
        output = StringIO()
        with override_settings(APP_BASE_URL="https://friends.example"):
            call_command("send_bet_reminders", stdout=output)
        self.assertIn("Sent 0 reminder email(s)", output.getvalue())
