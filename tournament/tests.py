from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import CompetitionSnapshot
from .services import (
    build_group_tables,
    build_knockout_stages,
    refresh_snapshot,
)


SAMPLE_PAYLOAD = {
    "matches": [
        {
            "id": 1,
            "stage": "GROUP_STAGE",
            "group": "GROUP_A",
            "status": "FINISHED",
            "homeTeam": {
                "id": 10,
                "name": "Mexico",
                "shortName": "Mexico",
                "tla": "MEX",
                "crest": "https://crests.football-data.org/10.svg",
            },
            "awayTeam": {
                "id": 20,
                "name": "USA",
                "shortName": "USA",
                "tla": "USA",
                "crest": "https://crests.football-data.org/20.svg",
            },
            "score": {
                "winner": "HOME_TEAM",
                "fullTime": {"home": 2, "away": 1},
            },
        },
        {
            "id": 2,
            "stage": "LAST_32",
            "group": None,
            "status": "FINISHED",
            "utcDate": "2026-06-28T18:00:00Z",
            "homeTeam": {"id": 10, "name": "Mexico", "shortName": "Mexico"},
            "awayTeam": {"id": 20, "name": "USA", "shortName": "USA"},
            "score": {
                "winner": "HOME_TEAM",
                "fullTime": {"home": 3, "away": 2},
            },
        },
    ]
}


@override_settings(
    FOOTBALL_DATA_API_TOKEN="",
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    },
)
class TournamentTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "player@example.com",
            "Player",
            "WorldCup!2026",
            is_active=True,
        )
        self.client.force_login(
            self.user,
            backend="accounts.backends.EmailBackend",
        )

    def test_group_tables_are_calculated_and_sorted(self):
        groups = build_group_tables(SAMPLE_PAYLOAD)
        group_a = groups[0]
        self.assertEqual(group_a["name"], "Group A")
        self.assertEqual(group_a["teams"][0]["name"], "Mexico")
        self.assertEqual(group_a["teams"][0]["points"], 3)
        self.assertEqual(group_a["teams"][1]["lost"], 1)
        self.assertEqual(len(groups), 12)

    def test_knockout_scores_and_winner_are_derived(self):
        stages = build_knockout_stages(SAMPLE_PAYLOAD)
        match = stages[0]["matches"][0]
        self.assertEqual(match["home_score"], 3)
        self.assertEqual(match["away_score"], 2)
        self.assertTrue(match["home_winner"])
        self.assertFalse(match["away_winner"])

    def test_unknown_knockout_scores_use_question_marks(self):
        payload = {
            "matches": [
                {
                    "id": 3,
                    "stage": "FINAL",
                    "utcDate": "2026-07-19T19:00:00Z",
                    "homeTeam": None,
                    "awayTeam": None,
                    "score": {"winner": None, "fullTime": {}},
                }
            ]
        }
        match = build_knockout_stages(payload)[-1]["matches"][0]
        self.assertEqual(match["home_score"], "?")
        self.assertEqual(match["away_score"], "?")

    @patch("tournament.views.get_snapshot")
    def test_standings_pages_render_cached_data(self, get_snapshot):
        get_snapshot.return_value = SimpleNamespace(
            payload=SAMPLE_PAYLOAD,
            fetched_at=timezone.now(),
            last_error="",
        )
        response = self.client.get(reverse("tournament:groups"))
        self.assertContains(response, "Group A")
        self.assertContains(response, "Mexico")
        self.assertContains(response, "USA")
        self.assertContains(response, "See Knockouts")
        self.assertContains(response, reverse("tournament:knockouts"))
        self.assertContains(response, "Team &gt;&gt;", html=True)
        self.assertContains(response, "team-code")
        self.assertContains(response, 'aria-current="page"')

        response = self.client.get(reverse("tournament:knockouts"))
        self.assertContains(response, "Round of 32")
        self.assertContains(response, "3")
        self.assertContains(response, "winner")
        self.assertContains(response, "See Groups")
        self.assertContains(response, reverse("tournament:groups"))
        self.assertContains(response, 'data-stage="LAST_32"')
        self.assertNotContains(response, 'data-stage="LAST_32" open')

    @patch("tournament.services._fetch_matches", return_value=SAMPLE_PAYLOAD)
    def test_snapshot_is_not_refetched_within_one_hour(self, fetch_matches):
        first = refresh_snapshot()
        second = refresh_snapshot()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(fetch_matches.call_count, 1)
        self.assertEqual(second.payload, SAMPLE_PAYLOAD)

    @patch(
        "tournament.services._fetch_matches",
        side_effect=Exception("The API should not be called."),
    )
    def test_failed_attempt_is_not_retried_within_one_hour(self, fetch_matches):
        CompetitionSnapshot.objects.create(
            key="world-cup-2026",
            last_attempt_at=timezone.now(),
            last_error="Previous API error",
        )
        snapshot = refresh_snapshot()
        self.assertEqual(snapshot.last_error, "Previous API error")
        fetch_matches.assert_not_called()

    def test_navigation_is_available_to_standard_users(self):
        response = self.client.get(reverse("home"))
        for label in (
            "Standings",
            "Schedules",
            "Betting Rules",
            "Make Bet",
            "Results",
        ):
            self.assertContains(response, label)
        self.assertContains(response, 'href="/#/"')
