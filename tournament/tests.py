from datetime import datetime, timedelta, timezone as datetime_timezone
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import Bet, CompetitionRefreshAttempt, CompetitionSnapshot
from .outcomes import build_played_bids_data
from .services import (
    RefreshInProgressError,
    RefreshRateLimitError,
    build_group_tables,
    build_knockout_stages,
    build_rankings,
    build_schedule,
    build_team_histories,
    calculate_settlements,
    get_snapshot,
    refresh_limit_status,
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
    FIELD_ENCRYPTION_KEY="L0d6_PkNlxxXRI2vS0FgfJKNRxQ4jKJss5cwaffVl_Q=",
    BLIND_INDEX_KEY="test-only-blind-index-key",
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

    def test_group_tables_prefer_official_api_positions(self):
        payload = {
            **SAMPLE_PAYLOAD,
            "officialStandings": {
                "standings": [
                    {
                        "stage": "GROUP_STAGE",
                        "type": "TOTAL",
                        "group": "GROUP_A",
                        "table": [
                            {
                                "position": 1,
                                "team": {
                                    "id": 20,
                                    "name": "USA",
                                    "shortName": "USA",
                                    "tla": "USA",
                                },
                                "playedGames": 1,
                                "won": 1,
                                "draw": 0,
                                "lost": 0,
                                "points": 3,
                                "goalsFor": 4,
                                "goalsAgainst": 0,
                                "goalDifference": 4,
                            },
                            {
                                "position": 2,
                                "team": {
                                    "id": 10,
                                    "name": "Mexico",
                                    "shortName": "Mexico",
                                    "tla": "MEX",
                                },
                                "playedGames": 1,
                                "won": 0,
                                "draw": 0,
                                "lost": 1,
                                "points": 0,
                                "goalsFor": 0,
                                "goalsAgainst": 4,
                                "goalDifference": -4,
                            },
                        ],
                    }
                ]
            },
        }

        group_a = build_group_tables(payload)[0]

        self.assertEqual(
            [team["name"] for team in group_a["teams"]],
            ["USA", "Mexico"],
        )
        self.assertEqual(group_a["teams"][0]["position"], 1)
        self.assertEqual(group_a["teams"][0]["points"], 3)

    def test_known_teams_use_uniform_flagcdn_assets(self):
        payload = {
            "matches": [
                {
                    "id": 10,
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "status": "TIMED",
                    "homeTeam": {"id": 30, "shortName": "Korea Republic"},
                    "awayTeam": {"id": 40, "shortName": "Czechia"},
                    "score": {"winner": None, "fullTime": {}},
                }
            ]
        }

        teams = {
            team["name"]: team
            for team in build_group_tables(payload)[0]["teams"]
        }
        self.assertEqual(
            teams["Korea Republic"]["crest"],
            "https://flagcdn.com/48x36/kr.png",
        )
        self.assertEqual(
            teams["Czechia"]["crest"],
            "https://flagcdn.com/48x36/cz.png",
        )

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
        self.assertEqual(match["home"]["name"], "TBD")
        self.assertEqual(match["away"]["name"], "TBD")

    def test_schedule_is_sorted_and_converted_to_zurich_time(self):
        payload = {
            "matches": [
                {
                    "id": 4,
                    "utcDate": "2026-06-12T20:00:00Z",
                    "status": "TIMED",
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_B",
                    "venue": "BMO Field Toronto",
                    "homeTeam": {"id": 30, "name": "Korea", "shortName": "Korea", "tla": "KOR"},
                    "awayTeam": {"id": 40, "name": "Czechia", "shortName": "Czechia", "tla": "CZE"},
                    "score": {"winner": None, "fullTime": {"home": None, "away": None}},
                },
                {
                    "id": 3,
                    "utcDate": "2026-06-11T18:00:00Z",
                    "status": "FINISHED",
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "venue": "Estadio Azteca",
                    "homeTeam": {"id": 10, "name": "Mexico", "shortName": "Mexico", "tla": "MEX"},
                    "awayTeam": {"id": 20, "name": "USA", "shortName": "USA", "tla": "USA"},
                    "score": {"winner": "HOME_TEAM", "fullTime": {"home": 2, "away": 0}},
                },
            ]
        }
        matches = build_schedule(payload)
        self.assertEqual([match["id"] for match in matches], [3, 4])
        self.assertEqual(matches[0]["kickoff"].hour, 20)
        self.assertEqual(matches[0]["host_country"], "Mexico")
        self.assertEqual(matches[1]["host_country"], "Canada")
        self.assertEqual(matches[0]["home_score"], 2)
        self.assertTrue(matches[0]["home_winner"])
        self.assertIsNone(matches[1]["home_score"])

    def test_team_histories_are_descending_and_keep_selected_team_on_left(self):
        payload = {
            "matches": [
                {
                    "id": 11,
                    "utcDate": "2026-06-12T18:00:00Z",
                    "status": "FINISHED",
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "homeTeam": {
                        "id": 10,
                        "shortName": "Mexico",
                        "tla": "MEX",
                    },
                    "awayTeam": {
                        "id": 20,
                        "shortName": "USA",
                        "tla": "USA",
                    },
                    "score": {
                        "winner": "HOME_TEAM",
                        "fullTime": {"home": 2, "away": 1},
                    },
                },
                {
                    "id": 12,
                    "utcDate": "2026-06-15T18:00:00Z",
                    "status": "FINISHED",
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "homeTeam": {
                        "id": 30,
                        "shortName": "Korea Republic",
                        "tla": "KOR",
                    },
                    "awayTeam": {
                        "id": 10,
                        "shortName": "Mexico",
                        "tla": "MEX",
                    },
                    "score": {
                        "winner": "DRAW",
                        "fullTime": {"home": 1, "away": 1},
                    },
                },
            ]
        }

        history = build_team_histories(
            payload,
            datetime(2026, 6, 16, tzinfo=datetime_timezone.utc),
        )["id-10"]

        self.assertEqual(
            [
                (
                    match["team"]["tla"],
                    match["team"]["score"],
                    match["rival"]["score"],
                    match["rival"]["tla"],
                )
                for match in history["matches"]
            ],
            [
                ("MEX", 1, 1, "KOR"),
                ("MEX", 2, 1, "USA"),
            ],
        )

    def test_schedule_uses_workbook_venue_fallback(self):
        payload = {
            "matches": [
                {
                    "id": 99,
                    "utcDate": "2026-06-11T19:00:00Z",
                    "status": "TIMED",
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "venue": None,
                    "homeTeam": {"id": 10, "name": "Mexico", "shortName": "Mexico"},
                    "awayTeam": {
                        "id": 20,
                        "name": "South Africa",
                        "shortName": "South Africa",
                    },
                    "score": {"winner": None, "fullTime": {}},
                }
            ]
        }
        match = build_schedule(payload)[0]
        self.assertEqual(match["host_country"], "Mexico")
        self.assertEqual(match["venue"], "Estadio Azteca")

    def test_api_venue_takes_precedence_over_workbook_fallback(self):
        payload = {
            "matches": [
                {
                    "id": 99,
                    "utcDate": "2026-06-11T19:00:00Z",
                    "status": "TIMED",
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "venue": "Estadio Akron",
                    "homeTeam": {"id": 10, "name": "Mexico", "shortName": "Mexico"},
                    "awayTeam": {
                        "id": 20,
                        "name": "South Africa",
                        "shortName": "South Africa",
                    },
                    "score": {"winner": None, "fullTime": {}},
                }
            ]
        }
        match = build_schedule(payload)[0]
        self.assertEqual(match["venue"], "Estadio Akron")

    @patch("tournament.views.timezone.now")
    @patch("tournament.views.get_snapshot")
    def test_schedule_page_renders_table_and_collapsible_cards(
        self,
        get_snapshot,
        now_mock,
    ):
        now_mock.return_value = datetime(
            2026,
            6,
            11,
            12,
            0,
            tzinfo=datetime_timezone.utc,
        )
        payload = {
            "matches": [
                {
                    "id": 3,
                    "utcDate": "2026-06-11T18:00:00Z",
                    "status": "FINISHED",
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "venue": "Estadio Azteca",
                    "homeTeam": {"id": 10, "name": "Mexico", "shortName": "Mexico", "tla": "MEX"},
                    "awayTeam": {"id": 20, "name": "USA", "shortName": "USA", "tla": "USA"},
                    "score": {"winner": "HOME_TEAM", "fullTime": {"home": 2, "away": 0}},
                }
            ]
        }
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=timezone.now(),
            last_error="",
        )
        response = self.client.get(reverse("tournament:schedules"))
        self.assertContains(response, "Schedules")
        self.assertContains(response, "Group A")
        self.assertContains(response, "Estadio Azteca")
        self.assertContains(response, "MEX v USA")
        self.assertContains(response, 'data-match-id="3"')
        self.assertContains(response, "schedule-kickoff-soon")
        self.assertContains(response, "schedule-score-pair")
        self.assertContains(response, "<b>2</b><span>:</span><b>0</b>", html=True)
        self.assertNotContains(response, "Zurich</dd>")
        self.assertContains(response, 'aria-current="page"')
        self.assertNotContains(response, 'data-match-id="3" open')

    @patch("tournament.views.timezone.now")
    @patch("tournament.views.get_snapshot")
    def test_mobile_schedule_header_states_use_next_day_11am_in_zurich(
        self,
        get_snapshot,
        now_mock,
    ):
        now = datetime(
            2026,
            6,
            12,
            20,
            0,
            tzinfo=datetime_timezone.utc,
        )
        now_mock.return_value = now
        payload = self.betting_payload(
            now,
            [
                timedelta(minutes=-1),
                timedelta(hours=13),
                timedelta(hours=13, minutes=1),
            ],
        )
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )

        response = self.client.get(reverse("tournament:schedules"))

        self.assertContains(
            response,
            'class="schedule-mobile-card schedule-kickoff-past"',
        )
        self.assertContains(
            response,
            'class="schedule-mobile-card schedule-kickoff-soon"',
        )
        self.assertContains(
            response,
            'class="schedule-mobile-card schedule-kickoff-future"',
        )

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

    @patch("tournament.services._fetch_standings", return_value={})
    @patch("tournament.services._fetch_matches", return_value=SAMPLE_PAYLOAD)
    def test_refresh_attempts_are_recorded_with_their_source(
        self,
        fetch_matches,
        fetch_standings,
    ):
        refresh_snapshot(force=True, source="admin")

        attempt = CompetitionRefreshAttempt.objects.get()
        self.assertEqual(attempt.source, "admin")
        self.assertEqual(refresh_limit_status()["count"], 1)

    @patch(
        "tournament.services._fetch_matches",
        side_effect=AssertionError("The API limit must be enforced first."),
    )
    def test_eleventh_refresh_within_one_hour_is_rejected(self, fetch_matches):
        CompetitionRefreshAttempt.objects.bulk_create(
            [CompetitionRefreshAttempt(source="admin") for _ in range(10)]
        )

        with self.assertRaises(RefreshRateLimitError):
            refresh_snapshot(force=True, source="admin")

        fetch_matches.assert_not_called()

    @patch(
        "tournament.services._fetch_matches",
        side_effect=AssertionError("An active refresh must not be duplicated."),
    )
    def test_forced_refresh_does_not_overlap_active_refresh(self, fetch_matches):
        CompetitionSnapshot.objects.create(
            key="world-cup-2026",
            last_attempt_at=timezone.now(),
            refresh_started_at=timezone.now(),
        )

        with self.assertRaises(RefreshInProgressError):
            refresh_snapshot(force=True)

        fetch_matches.assert_not_called()

    @patch(
        "tournament.services._fetch_standings",
        return_value={"standings": [{"group": "GROUP_A"}]},
    )
    @patch("tournament.services._fetch_matches", return_value=SAMPLE_PAYLOAD)
    def test_snapshot_caches_official_standings(
        self,
        fetch_matches,
        fetch_standings,
    ):
        snapshot = refresh_snapshot()

        self.assertEqual(fetch_matches.call_count, 1)
        self.assertEqual(fetch_standings.call_count, 1)
        self.assertEqual(
            snapshot.payload["officialStandings"],
            {"standings": [{"group": "GROUP_A"}]},
        )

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

    @patch(
        "tournament.services._fetch_matches",
        side_effect=AssertionError("Page reads must not call the API."),
    )
    def test_cached_snapshot_reads_never_call_api(self, fetch_matches):
        snapshot = get_snapshot()
        self.assertEqual(snapshot.payload, {})
        fetch_matches.assert_not_called()

    def test_navigation_is_available_to_standard_users(self):
        response = self.client.get(reverse("home"))
        for label in (
            "Betting Rules",
            "Make Bet",
            "Outcomes",
            "Info",
        ):
            self.assertContains(response, label)
        self.assertContains(response, reverse("tournament:outcomes"))
        self.assertContains(response, reverse("tournament:info"))
        self.assertContains(response, reverse("tournament:rules"))
        self.assertContains(response, 'class="desktop-info-menu"')
        self.assertContains(response, 'class="desktop-info-submenu"')
        self.assertContains(response, 'class="mobile-info-menu"')
        self.assertContains(response, 'class="mobile-info-submenu"')
        self.assertContains(response, "Info overview")
        self.assertNotContains(
            response,
            f'data-nav-key="standings" href="{reverse("tournament:index")}"',
        )
        self.assertNotContains(
            response,
            f'data-nav-key="schedules" href="{reverse("tournament:schedules")}"',
        )
        self.assertNotContains(
            response,
            f'data-nav-key="rankings" href="{reverse("tournament:rankings")}"',
        )
        content = response.content.decode()
        self.assertLess(
            content.index('data-nav-key="outcomes"'),
            content.index('data-nav-key="info"'),
        )

    def test_info_page_links_to_tournament_information_pages(self):
        response = self.client.get(reverse("tournament:info"))

        self.assertContains(response, "Info")
        self.assertContains(response, reverse("tournament:index"))
        self.assertContains(response, reverse("tournament:schedules"))
        self.assertContains(response, reverse("tournament:rankings"))
        self.assertContains(response, "Group tables and knockout fixtures")
        self.assertContains(response, 'data-nav-key="info"')
        self.assertContains(response, 'aria-current="page"')

    def test_info_page_is_translated(self):
        self.user.language = "ru"
        self.user.save(update_fields=["language"])

        response = self.client.get(reverse("tournament:info"))

        self.assertContains(response, "Инфо")
        self.assertContains(response, "Турнирные таблицы")
        self.assertContains(response, "Расписание")
        self.assertContains(response, "Рейтинги")

    def test_rankings_page_uses_spreadsheet_data_and_sortable_headers(self):
        rows = build_rankings()

        self.assertEqual(len(rows), 48)
        self.assertEqual(rows[0]["team"], "Algeria")
        self.assertEqual(rows[0]["rank"], 28)
        self.assertTrue(all(row["crest"] for row in rows))

        response = self.client.get(reverse("tournament:rankings"))

        self.assertContains(response, "FIFA Men's World Ranking")
        self.assertContains(response, "out of 211 teams")
        self.assertContains(
            response,
            "https://inside.fifa.com/fifa-world-ranking/men",
        )
        self.assertContains(response, "Bosnia and Herzegovina")
        self.assertContains(response, "Curaçao")
        self.assertContains(response, 'data-sort-key="group"')
        self.assertContains(response, 'data-sort-key="team"')
        self.assertContains(response, 'data-sort-key="rank"')
        self.assertContains(response, 'title="Sort by Group"')
        self.assertContains(response, 'title="Sort by Team names"')
        self.assertContains(response, 'title="Sort by Ranks"')
        self.assertContains(response, "js/rankings.js")
        self.assertContains(
            response,
            f'data-nav-key="info" href="{reverse("tournament:info")}"',
        )
        self.assertContains(response, 'aria-current="page"')

    def test_rankings_page_translates_labels_but_not_team_or_group_names(self):
        self.user.language = "uk"
        self.user.save(update_fields=["language"])

        response = self.client.get(reverse("tournament:rankings"))

        self.assertContains(response, "Рейтинги")
        self.assertContains(response, "Група")
        self.assertContains(response, "Команда")
        self.assertContains(response, 'title="Сортувати за групою"')
        self.assertContains(response, "Korea Republic")
        self.assertContains(response, 'data-group="A"')

    def test_rules_page_is_collapsible_and_active_in_navigation(self):
        response = self.client.get(reverse("tournament:rules"))
        self.assertContains(response, "FIFAriends Rules Explained")
        self.assertContains(response, "Do I have a duty to place bets?")
        self.assertContains(response, "What happens if nobody predicts the exact score?")
        self.assertContains(response, "Final note")
        self.assertContains(response, 'data-rule-id="duty"')
        self.assertNotContains(response, 'data-rule-id="duty" open')
        self.assertContains(response, 'aria-current="page"')

    def betting_payload(self, now, offsets):
        matches = []
        for index, offset in enumerate(offsets, start=1):
            matches.append(
                {
                    "id": 8000 + index,
                    "utcDate": (now + offset).isoformat().replace("+00:00", "Z"),
                    "status": "TIMED",
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "venue": "Estadio Azteca",
                    "homeTeam": {
                        "id": 100 + index,
                        "name": f"Home {index}",
                        "shortName": f"Home {index}",
                        "tla": f"H{index}",
                    },
                    "awayTeam": {
                        "id": 200 + index,
                        "name": f"Away {index}",
                        "shortName": f"Away {index}",
                        "tla": f"A{index}",
                    },
                    "score": {"winner": None, "fullTime": {}},
                }
            )
        return {"matches": matches}

    def betting_now(self):
        return datetime(2026, 6, 7, 12, 0, tzinfo=datetime_timezone.utc)

    def settlement_payload(
        self,
        *,
        match_id=9001,
        utc_date="2026-06-11T18:00:00Z",
        status="FINISHED",
        home_score=2,
        away_score=1,
        penalties=None,
    ):
        winner = None
        if home_score is not None and away_score is not None:
            winner = (
                "HOME_TEAM"
                if home_score > away_score
                else "AWAY_TEAM" if away_score > home_score else "DRAW"
            )
        score = {
            "winner": winner,
            "fullTime": {"home": home_score, "away": away_score},
        }
        if penalties is not None:
            score["penalties"] = {
                "home": penalties[0],
                "away": penalties[1],
            }
        return {
            "matches": [
                {
                    "id": match_id,
                    "utcDate": utc_date,
                    "status": status,
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "homeTeam": {
                        "id": 10,
                        "name": "Mexico",
                        "shortName": "Mexico",
                        "tla": "MEX",
                    },
                    "awayTeam": {
                        "id": 20,
                        "name": "USA",
                        "shortName": "USA",
                        "tla": "USA",
                    },
                    "score": score,
                }
            ]
        }

    def create_bet(self, user, match_id, prediction, created_at):
        bet = Bet(user=user, match_id=match_id)
        bet.prediction = prediction
        bet.save()
        Bet.objects.filter(pk=bet.pk).update(created_at=created_at)
        bet.refresh_from_db()
        return bet

    def test_exact_winner_remainder_goes_to_earliest_qualifying_bidder(self):
        users = [self.user]
        for index in range(2, 5):
            users.append(
                User.objects.create_user(
                    f"player{index}@example.com",
                    f"Player {index}",
                    "WorldCup!2026",
                    is_active=True,
                )
            )
        created = self.betting_now()
        predictions = [(2, 1), (2, 1), (2, 1), (0, 0)]
        for index, (user, prediction) in enumerate(zip(users, predictions)):
            self.create_bet(
                user,
                9001,
                prediction,
                created + timedelta(seconds=index),
            )

        settlement = calculate_settlements(
            self.settlement_payload(),
            Bet.objects.select_related("user").all(),
        )[0]
        participants = settlement["participants"]
        self.assertEqual(
            [participant["win_points"] for participant in participants],
            [134, 133, 133, 0],
        )
        self.assertEqual(
            [participant["balance"] for participant in participants],
            [34, 33, 33, -100],
        )
        self.assertEqual(sum(item["balance"] for item in participants), 0)

    def test_second_prize_distribution_is_integer_and_zero_sum(self):
        users = [self.user]
        for index in range(2, 6):
            users.append(
                User.objects.create_user(
                    f"second{index}@example.com",
                    f"Second {index}",
                    "WorldCup!2026",
                    is_active=True,
                )
            )
        created = self.betting_now()
        predictions = [(2, 0), (2, 0), (2, 0), (1, 0), (0, 0)]
        for index, (user, prediction) in enumerate(zip(users, predictions)):
            self.create_bet(
                user,
                9001,
                prediction,
                created + timedelta(seconds=index),
            )

        participants = calculate_settlements(
            self.settlement_payload(),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]
        self.assertEqual(
            [item["second_prize_points"] for item in participants],
            [84, 83, 83, 0, 0],
        )
        self.assertEqual(
            [item["returned_points"] for item in participants],
            [50, 50, 50, 50, 50],
        )
        self.assertEqual(
            [item["balance"] for item in participants],
            [34, 33, 33, -50, -50],
        )
        self.assertEqual(sum(item["balance"] for item in participants), 0)

    @override_settings(SECOND_PRIZE_RULE_V2_CUTOFF="2026-06-11T17:00:00Z")
    def test_new_second_prize_rule_qualifies_non_losing_team_on_draw(self):
        users = [self.user]
        for index in range(2, 8):
            users.append(
                User.objects.create_user(
                    f"draw{index}@example.com",
                    f"Draw {index}",
                    None,
                    is_active=True,
                )
            )
        predictions = [(2, 1), (1, 2), (2, 0), (0, 2), (3, 2), (1, 1), (0, 0)]
        created = self.betting_now()
        for index, (user, prediction) in enumerate(zip(users, predictions)):
            self.create_bet(
                user,
                9001,
                prediction,
                created + timedelta(seconds=index),
            )

        participants = calculate_settlements(
            self.settlement_payload(home_score=2, away_score=2),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]

        self.assertEqual(
            [item["is_second_prize_winner"] for item in participants],
            [True, True, True, True, False, False, False],
        )
        self.assertEqual(sum(item["balance"] for item in participants), 0)

    @override_settings(SECOND_PRIZE_RULE_V2_CUTOFF="2026-06-11T18:00:00Z")
    def test_old_second_prize_rule_remains_for_deadlines_before_cutoff(self):
        friend = User.objects.create_user(
            "old-draw@example.com",
            "Old Draw",
            None,
            is_active=True,
        )
        created = self.betting_now()
        self.create_bet(self.user, 9001, (2, 1), created)
        self.create_bet(friend, 9001, (1, 2), created + timedelta(seconds=1))

        participants = calculate_settlements(
            self.settlement_payload(home_score=2, away_score=2),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]

        self.assertFalse(any(item["is_second_prize_winner"] for item in participants))
        self.assertEqual([item["returned_points"] for item in participants], [100, 100])

    @override_settings(SECOND_PRIZE_RULE_V2_CUTOFF="2026-06-11T17:00:00Z")
    def test_exact_draw_prediction_keeps_priority_over_second_prize(self):
        exact = User.objects.create_user(
            "exact-draw@example.com",
            "Exact Draw",
            None,
            is_active=True,
        )
        created = self.betting_now()
        self.create_bet(self.user, 9001, (2, 1), created)
        self.create_bet(exact, 9001, (2, 2), created + timedelta(seconds=1))

        participants = calculate_settlements(
            self.settlement_payload(home_score=2, away_score=2),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]

        self.assertFalse(participants[0]["is_second_prize_winner"])
        self.assertTrue(participants[1]["is_winner"])
        self.assertEqual([item["balance"] for item in participants], [-100, 100])

    @override_settings(SECOND_PRIZE_RULE_V2_CUTOFF="2026-06-11T17:00:00Z")
    def test_zero_zero_has_no_non_exact_second_prize_winner(self):
        friend = User.objects.create_user(
            "nil-draw@example.com",
            "Nil Draw",
            None,
            is_active=True,
        )
        created = self.betting_now()
        self.create_bet(self.user, 9001, (1, 0), created)
        self.create_bet(friend, 9001, (0, 1), created + timedelta(seconds=1))

        participants = calculate_settlements(
            self.settlement_payload(home_score=0, away_score=0),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]

        self.assertFalse(any(item["is_second_prize_winner"] for item in participants))
        self.assertEqual([item["returned_points"] for item in participants], [100, 100])

    @override_settings(SECOND_PRIZE_RULE_V2_CUTOFF="2026-06-11T17:00:00Z")
    def test_new_second_prize_rule_is_unchanged_for_decisive_result(self):
        friend = User.objects.create_user(
            "decisive@example.com",
            "Decisive",
            None,
            is_active=True,
        )
        created = self.betting_now()
        self.create_bet(self.user, 9001, (2, 0), created)
        self.create_bet(friend, 9001, (1, 2), created + timedelta(seconds=1))

        participants = calculate_settlements(
            self.settlement_payload(home_score=2, away_score=1),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]

        self.assertTrue(participants[0]["is_second_prize_winner"])
        self.assertFalse(participants[1]["is_second_prize_winner"])

    @override_settings(SECOND_PRIZE_RULE_V3_CUTOFF="2026-06-16T11:00:00Z")
    def test_v3_decisive_result_awards_fallback_when_no_better_winner_exists(self):
        users = [self.user]
        for index in range(2, 5):
            users.append(
                User.objects.create_user(
                    f"v3-decisive{index}@example.com",
                    f"V3 Decisive {index}",
                    None,
                    is_active=True,
                )
            )
        created = self.betting_now()
        predictions = [(1, 0), (3, 0), (0, 1), (1, 1)]
        for index, (user, prediction) in enumerate(zip(users, predictions)):
            self.create_bet(
                user,
                9001,
                prediction,
                created + timedelta(seconds=index),
            )

        participants = calculate_settlements(
            self.settlement_payload(utc_date="2026-06-16T13:45:00Z"),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]

        self.assertEqual(
            [item["is_second_prize_winner"] for item in participants],
            [True, True, False, False],
        )
        self.assertEqual(
            [item["second_prize_points"] for item in participants],
            [100, 100, 0, 0],
        )
        self.assertEqual([item["returned_points"] for item in participants], [50] * 4)
        self.assertEqual(
            [item["balance"] for item in participants],
            [50, 50, -50, -50],
        )
        self.assertEqual(sum(item["balance"] for item in participants), 0)

    @override_settings(SECOND_PRIZE_RULE_V3_CUTOFF="2026-06-16T11:00:00Z")
    def test_v3_decisive_result_second_level_has_priority_over_fallback(self):
        friend = User.objects.create_user(
            "v3-priority@example.com",
            "V3 Priority",
            None,
            is_active=True,
        )
        created = self.betting_now()
        self.create_bet(self.user, 9001, (2, 0), created)
        self.create_bet(friend, 9001, (1, 0), created + timedelta(seconds=1))

        participants = calculate_settlements(
            self.settlement_payload(utc_date="2026-06-16T13:45:00Z"),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]

        self.assertTrue(participants[0]["is_second_prize_winner"])
        self.assertFalse(participants[1]["is_second_prize_winner"])
        self.assertEqual([item["second_prize_points"] for item in participants], [100, 0])
        self.assertEqual([item["balance"] for item in participants], [50, -50])

    @override_settings(SECOND_PRIZE_RULE_V3_CUTOFF="2026-06-16T11:00:00Z")
    def test_v3_draw_result_awards_draw_predictions_before_fallback(self):
        users = [self.user]
        for index in range(2, 5):
            users.append(
                User.objects.create_user(
                    f"v3-draw{index}@example.com",
                    f"V3 Draw {index}",
                    None,
                    is_active=True,
                )
            )
        created = self.betting_now()
        predictions = [(1, 1), (0, 0), (2, 1), (1, 2)]
        for index, (user, prediction) in enumerate(zip(users, predictions)):
            self.create_bet(
                user,
                9001,
                prediction,
                created + timedelta(seconds=index),
            )

        participants = calculate_settlements(
            self.settlement_payload(
                utc_date="2026-06-16T13:45:00Z",
                home_score=2,
                away_score=2,
            ),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]

        self.assertEqual(
            [item["is_second_prize_winner"] for item in participants],
            [True, True, False, False],
        )
        self.assertEqual(
            [item["second_prize_points"] for item in participants],
            [100, 100, 0, 0],
        )
        self.assertEqual([item["balance"] for item in participants], [50, 50, -50, -50])

    @override_settings(SECOND_PRIZE_RULE_V3_CUTOFF="2026-06-16T11:00:00Z")
    def test_v3_draw_result_awards_fallback_when_no_draw_prediction_exists(self):
        users = [self.user]
        for index in range(2, 5):
            users.append(
                User.objects.create_user(
                    f"v3-draw-fallback{index}@example.com",
                    f"V3 Draw Fallback {index}",
                    None,
                    is_active=True,
                )
            )
        created = self.betting_now()
        predictions = [(2, 1), (1, 2), (3, 2), (2, 3)]
        for index, (user, prediction) in enumerate(zip(users, predictions)):
            self.create_bet(
                user,
                9001,
                prediction,
                created + timedelta(seconds=index),
            )

        participants = calculate_settlements(
            self.settlement_payload(
                utc_date="2026-06-16T13:45:00Z",
                home_score=2,
                away_score=2,
            ),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]

        self.assertEqual(
            [item["is_second_prize_winner"] for item in participants],
            [True, True, False, False],
        )
        self.assertEqual(
            [item["second_prize_points"] for item in participants],
            [100, 100, 0, 0],
        )
        self.assertEqual([item["balance"] for item in participants], [50, 50, -50, -50])

    @override_settings(
        SECOND_PRIZE_RULE_V2_CUTOFF="2026-06-11T17:00:00Z",
        SECOND_PRIZE_RULE_V3_CUTOFF="2026-06-16T11:00:00Z",
    )
    def test_v3_rule_does_not_apply_before_its_cutoff(self):
        friend = User.objects.create_user(
            "v3-cutoff@example.com",
            "V3 Cutoff",
            None,
            is_active=True,
        )
        created = self.betting_now()
        self.create_bet(self.user, 9001, (1, 1), created)
        self.create_bet(friend, 9001, (0, 0), created + timedelta(seconds=1))

        participants = calculate_settlements(
            self.settlement_payload(home_score=2, away_score=2),
            Bet.objects.select_related("user").all(),
        )[0]["participants"]

        self.assertFalse(any(item["is_second_prize_winner"] for item in participants))
        self.assertEqual([item["returned_points"] for item in participants], [100, 100])

    def test_shootout_goals_are_added_to_settlement_score(self):
        friend = User.objects.create_user(
            "shootout@example.com",
            "Shootout",
            "WorldCup!2026",
            is_active=True,
        )
        created = self.betting_now()
        self.create_bet(self.user, 9001, (1, 1), created)
        self.create_bet(friend, 9001, (6, 5), created + timedelta(seconds=1))

        settlement = calculate_settlements(
            self.settlement_payload(
                home_score=6,
                away_score=5,
                penalties=(5, 4),
            ),
            Bet.objects.select_related("user").all(),
        )[0]
        self.assertEqual(settlement["match"]["settlement_home_score"], 6)
        self.assertEqual(settlement["match"]["settlement_away_score"], 5)
        self.assertFalse(settlement["participants"][0]["is_winner"])
        self.assertTrue(settlement["participants"][1]["is_winner"])

    def test_cancelled_match_refunds_every_stake(self):
        friend = User.objects.create_user(
            "refund@example.com",
            "Refund",
            "WorldCup!2026",
            is_active=True,
        )
        created = self.betting_now()
        self.create_bet(self.user, 9001, (1, 0), created)
        self.create_bet(friend, 9001, (0, 1), created + timedelta(seconds=1))
        payload = self.settlement_payload(
            status="CANCELLED",
            home_score=None,
            away_score=None,
        )

        participants = calculate_settlements(
            payload,
            Bet.objects.select_related("user").all(),
        )[0]["participants"]
        self.assertEqual([item["returned_points"] for item in participants], [100, 100])
        self.assertEqual([item["balance"] for item in participants], [0, 0])

    def test_outcomes_index_links_to_pending_and_played_bids(self):
        response = self.client.get(reverse("tournament:outcomes"))
        self.assertContains(response, "Pending bids")
        self.assertContains(response, "Played bids")
        self.assertContains(response, reverse("tournament:pending-bids"))
        self.assertContains(response, reverse("tournament:played-bids"))
        self.assertContains(response, 'aria-current="page"')

    def test_outcomes_index_uses_requested_ukrainian_and_russian_copy(self):
        translations = {
            "uk": (
                "Поточні ставки",
                "Ваші ставки на майбутні матчі",
                "Зіграні матчі - результати ставок",
            ),
            "ru": (
                "Открытые ставки",
                "Ваши ставки на предстоящие матчи",
                "Завершенные матчи - результаты ставок",
            ),
        }
        for language, expected in translations.items():
            with self.subTest(language=language):
                self.user.language = language
                self.user.save(update_fields=["language"])
                response = self.client.get(reverse("tournament:outcomes"))
                for text in expected:
                    self.assertContains(response, text)

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_pending_bids_show_prediction_jackpot_and_status(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(now, [timedelta(hours=2)])
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        match_id = payload["matches"][0]["id"]
        friend = User.objects.create_user(
            "pending@example.com",
            "Pending Friend",
            "WorldCup!2026",
            is_active=True,
        )
        self.create_bet(self.user, match_id, (2, 1), now)
        self.create_bet(friend, match_id, (0, 0), now + timedelta(seconds=1))

        response = self.client.get(reverse("tournament:pending-bids"))
        self.assertContains(response, "Home 1")
        self.assertContains(response, "Away 1")
        self.assertContains(response, "200")
        self.assertContains(response, "Editable until")
        self.assertContains(
            response,
            f'href="{reverse("tournament:open-biddings")}?bets=placed">'
            "Editable until</a>",
            count=2,
        )
        self.assertContains(response, "See Played Bids")

        self.user.language = "ru"
        self.user.save(update_fields=["language"])
        response = self.client.get(reverse("tournament:pending-bids"))
        self.assertContains(response, "Редактируема до", count=2)

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_pending_bids_uses_requested_closed_status_translations(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(now, [timedelta(minutes=20)])
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        self.create_bet(self.user, payload["matches"][0]["id"], (1, 0), now)

        for language, expected in (
            ("uk", "Редагування більше неможливе"),
            ("ru", "Редактирование более невозможно"),
        ):
            with self.subTest(language=language):
                self.user.language = language
                self.user.save(update_fields=["language"])
                response = self.client.get(reverse("tournament:pending-bids"))
                self.assertContains(response, expected, count=2)

    @patch("tournament.views.get_snapshot")
    def test_played_bids_show_summary_and_detailed_zero_sum_rows(
        self,
        get_snapshot,
    ):
        payload = self.settlement_payload()
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=self.betting_now(),
            last_error="",
        )
        friend = User.objects.create_user(
            "played@example.com",
            "Played Friend",
            "WorldCup!2026",
            is_active=True,
        )
        never_bet = User.objects.create_user(
            "never@example.com",
            "Never Bet",
            "WorldCup!2026",
            is_active=True,
        )
        created = self.betting_now()
        self.create_bet(self.user, 9001, (2, 1), created)
        self.create_bet(friend, 9001, (0, 0), created + timedelta(seconds=1))

        response = self.client.get(reverse("tournament:played-bids"))
        self.assertContains(response, "Summary")
        self.assertContains(response, "Details")
        self.assertContains(
            response,
            '<details class="outcome-section" open>\n'
            '        <summary><span>Summary</span>',
        )
        self.assertContains(
            response,
            '<details class="outcome-section">\n'
            '        <summary><span>Details</span>',
        )
        self.assertNotContains(response, 'class="outcome-subheading')
        self.assertContains(response, "Number of bets")
        self.assertContains(response, "Points balance")
        self.assertContains(response, self.user.nickname)
        self.assertContains(response, friend.nickname)
        self.assertNotContains(response, never_bet.nickname)
        self.assertContains(response, "Clean win points")
        self.assertContains(response, "Bet price")
        self.assertContains(response, ">Bet<", html=False)
        self.assertContains(response, "Returned points")
        self.assertContains(response, 'data-outcome-toggle="match-9001"')
        self.assertContains(response, 'data-outcome-dialog="outcome-dialog-9001"')
        self.assertContains(response, "Your points")
        self.assertContains(response, "Semi-wins")
        self.assertContains(response, "2 : 1")
        self.assertContains(response, "See Pending Bids")
        self.assertContains(response, "data-points-chart-open", count=2)
        self.assertContains(response, 'id="points-balance-chart-data"')
        self.assertContains(response, "data-points-chart-dialog")
        self.assertContains(response, "data-points-chart-axis")
        self.assertContains(response, "played-chart-mobile-trigger")
        self.assertContains(response, "Historic cumulative points balance")

    def test_played_bids_chart_data_is_chronological_and_cumulative(self):
        friend = User.objects.create_user(
            "chart@example.com",
            "Chart Friend",
            "WorldCup!2026",
            is_active=True,
        )
        first_match = self.settlement_payload()["matches"][0]
        second_match = {
            **first_match,
            "id": 9002,
            "utcDate": "2026-06-12T18:00:00Z",
            "score": {
                "winner": "AWAY_TEAM",
                "fullTime": {"home": 0, "away": 1},
            },
        }
        payload = {"matches": [first_match, second_match]}
        created = self.betting_now()
        self.create_bet(self.user, 9001, (2, 1), created)
        self.create_bet(friend, 9001, (0, 0), created + timedelta(seconds=1))
        self.create_bet(self.user, 9002, (1, 0), created + timedelta(seconds=2))
        self.create_bet(friend, 9002, (0, 1), created + timedelta(seconds=3))

        data = build_played_bids_data(
            snapshot=SimpleNamespace(
                payload=payload,
                fetched_at=created,
                last_error="",
            )
        )
        series = {
            item["name"]: item["values"]
            for item in data["chart_data"]["series"]
        }

        self.assertEqual(
            [match["id"] for match in data["chart_data"]["matches"]],
            [9001, 9002],
        )
        self.assertEqual(series[self.user.nickname], [100, 0])
        self.assertEqual(series[friend.nickname], [-100, 0])

    def test_played_bids_summary_and_chart_series_are_sorted_by_points(self):
        friend = User.objects.create_user(
            "leader@example.com",
            "Points Leader",
            "WorldCup!2026",
            is_active=True,
        )
        created = self.betting_now()
        self.create_bet(self.user, 9001, (0, 0), created)
        self.create_bet(friend, 9001, (2, 1), created + timedelta(seconds=1))

        data = build_played_bids_data(
            snapshot=SimpleNamespace(
                payload=self.settlement_payload(),
                fetched_at=created,
                last_error="",
            )
        )

        expected_order = [friend.nickname, self.user.nickname]
        self.assertEqual(
            [summary["user"].nickname for summary in data["summaries"]],
            expected_order,
        )
        self.assertEqual(
            [series["name"] for series in data["chart_data"]["series"]],
            expected_order,
        )
        self.assertEqual(
            data["summary_lines"][-1]["values"],
            [100, -100],
        )

    @patch("tournament.views.get_snapshot")
    def test_played_bids_uses_requested_ukrainian_headers(self, get_snapshot):
        get_snapshot.return_value = SimpleNamespace(
            payload=self.settlement_payload(),
            fetched_at=self.betting_now(),
            last_error="",
        )
        self.create_bet(self.user, 9001, (2, 1), self.betting_now())
        self.user.language = "uk"
        self.user.save(update_fields=["language"])

        response = self.client.get(reverse("tournament:played-bids"))

        self.assertContains(response, "Підсумкова таблиця")
        self.assertContains(response, "Детально")
        self.assertContains(response, "МАТЧІ")
        self.assertContains(response, "Перегляньте поточні ставки")

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_open_biddings_keeps_past_matches_until_they_are_settled(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(
            now,
            [
                timedelta(hours=-4),
                timedelta(hours=2),
                timedelta(hours=144),
                timedelta(hours=145),
                timedelta(hours=-6),
            ],
        )
        payload["matches"][0]["status"] = "FINISHED"
        payload["matches"][0]["score"] = {
            "winner": "HOME_TEAM",
            "fullTime": {"home": 2, "away": 1},
        }
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        response = self.client.get(reverse("tournament:open-biddings"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Place bet", count=3)
        self.assertNotContains(response, "Update bet")
        self.assertNotContains(response, "Home 1")
        self.assertContains(response, "Home 2")
        self.assertContains(response, "Home 3")
        self.assertNotContains(response, "Home 4")
        self.assertContains(response, "Home 5")
        self.assertContains(response, "bet-card-locked")
        self.assertContains(
            response,
            'value="all" data-bet-filter>',
        )
        self.assertContains(
            response,
            'value="placed" data-bet-filter>',
        )
        self.assertContains(
            response,
            'value="unplaced" data-bet-filter checked>',
        )
        self.assertContains(response, 'aria-current="page"')

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_open_biddings_filter_marks_cards_and_supports_placed_default(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(
            now,
            [timedelta(hours=2), timedelta(hours=3)],
        )
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        self.create_bet(self.user, payload["matches"][0]["id"], (2, 1), now)

        response = self.client.get(
            reverse("tournament:open-biddings"),
            {"bets": "placed"},
        )

        self.assertContains(
            response,
            'value="all" data-bet-filter>',
        )
        self.assertContains(
            response,
            'value="placed" data-bet-filter checked>',
        )
        self.assertContains(
            response,
            'value="unplaced" data-bet-filter>',
        )
        self.assertContains(response, 'data-bet-card-status="placed"')
        self.assertContains(response, 'data-bet-card-status="unplaced"')
        self.assertLess(
            response.content.index(b"Home 1"),
            response.content.index(b"Home 2"),
        )

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_no_open_biddings_message_shows_nearest_match(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        get_snapshot.return_value = SimpleNamespace(
            payload=self.betting_payload(now, [timedelta(hours=200)]),
            fetched_at=now,
            last_error="",
        )
        response = self.client.get(reverse("tournament:open-biddings"))
        self.assertContains(response, "No bids can be placed at the moment")
        self.assertContains(response, "Home 1 vs Away 1")
        self.assertContains(response, "bet from")

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_bet_participation_text_reflects_active_bets(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(now, [timedelta(hours=2)])
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        match_id = payload["matches"][0]["id"]

        response = self.client.get(reverse("tournament:open-biddings"))
        self.assertContains(response, "No bids yet for this match")

        friend = User.objects.create_user(
            "friend@example.com",
            "Friend",
            "WorldCup!2026",
            is_active=True,
        )
        friend_bet = Bet(user=friend, match_id=match_id)
        friend_bet.prediction = (1, 0)
        friend_bet.save()

        response = self.client.get(reverse("tournament:open-biddings"))
        self.assertContains(response, "1 friend made a bet")

        user_bet = Bet(user=self.user, match_id=match_id)
        user_bet.prediction = (2, 1)
        user_bet.save()

        response = self.client.get(reverse("tournament:open-biddings"))
        self.assertContains(response, "You and 1 friend made bets")

        friend_bet.delete()
        response = self.client.get(reverse("tournament:open-biddings"))
        self.assertContains(response, "You made a bet")

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_open_biddings_includes_cached_team_history_dialog_data(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(now, [timedelta(hours=2)])
        payload["matches"].append(
            {
                "id": 7000,
                "utcDate": (now - timedelta(days=1))
                .isoformat()
                .replace("+00:00", "Z"),
                "status": "FINISHED",
                "stage": "GROUP_STAGE",
                "group": "GROUP_A",
                "homeTeam": {
                    "id": 101,
                    "name": "Home 1",
                    "shortName": "Home 1",
                    "tla": "H1",
                },
                "awayTeam": {
                    "id": 999,
                    "name": "Rival",
                    "shortName": "Rival",
                    "tla": "RIV",
                },
                "score": {
                    "winner": "HOME_TEAM",
                    "fullTime": {"home": 2, "away": 1},
                },
            }
        )
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )

        response = self.client.get(reverse("tournament:open-biddings"))

        self.assertContains(response, 'data-team-history="id-101"')
        self.assertContains(response, 'id="team-history-data"')
        self.assertContains(response, 'class="team-history-dialog"')
        self.assertContains(response, '"tla": "H1"')
        self.assertContains(response, '"tla": "RIV"')
        self.assertContains(response, '"score": 2')
        self.assertContains(response, '"score": 1')

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_open_biddings_shows_ranks_and_places_away_flag_last(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = {
            "matches": [
                {
                    "id": 8100,
                    "utcDate": (now + timedelta(hours=2))
                    .isoformat()
                    .replace("+00:00", "Z"),
                    "status": "TIMED",
                    "stage": "GROUP_STAGE",
                    "group": "GROUP_A",
                    "homeTeam": {
                        "id": 10,
                        "name": "Mexico",
                        "shortName": "Mexico",
                        "tla": "MEX",
                    },
                    "awayTeam": {
                        "id": 30,
                        "name": "Korea Republic",
                        "shortName": "Korea Republic",
                        "tla": "KOR",
                    },
                    "score": {"winner": None, "fullTime": {}},
                }
            ]
        }
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )

        response = self.client.get(reverse("tournament:open-biddings"))
        content = response.content.decode()
        away_team_start = content.index('class="bet-team bet-team-away"')
        away_team_end = content.index("</span>", away_team_start)
        away_team_markup = content[away_team_start:away_team_end]

        self.assertContains(response, "bet-team-rank-home\">14</span>")
        self.assertContains(response, "bet-team-rank-away\">25</span>")
        self.assertLess(
            away_team_markup.index("<strong>Korea Republic</strong>"),
            away_team_markup.index('class="bet-header-flag"'),
        )

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_plural_participation_text_is_translated(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(now, [timedelta(hours=2)])
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        match_id = payload["matches"][0]["id"]
        for index in range(2):
            friend = User.objects.create_user(
                f"plural{index}@example.com",
                f"Plural {index}",
                "WorldCup!2026",
                is_active=True,
            )
            self.create_bet(friend, match_id, (index, 0), now)

        for language, expected in (
            ("uk", "2 друзі зробили ставки"),
            ("ru", "2 друга сделали ставки"),
        ):
            with self.subTest(language=language):
                self.user.language = language
                self.user.save(update_fields=["language"])
                response = self.client.get(reverse("tournament:open-biddings"))
                self.assertContains(response, expected)
                self.assertNotContains(response, "2 friends made bets")

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_bet_can_be_created_updated_and_cancelled(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(now, [timedelta(hours=2)])
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        match_id = payload["matches"][0]["id"]

        response = self.client.post(
            reverse("tournament:open-biddings"),
            {
                "match_id": match_id,
                "action": "confirm",
                "home_score": "2",
                "away_score": "1",
            },
        )
        self.assertRedirects(response, reverse("tournament:open-biddings"))
        bet = Bet.objects.get(user=self.user, match_id=match_id)
        self.assertEqual(bet.prediction, (2, 1))
        self.assertNotIn("2:1", bet.encrypted_prediction)

        response = self.client.get(reverse("tournament:open-biddings"))
        self.assertContains(response, 'value="2"')
        self.assertContains(response, 'value="1"')
        self.assertContains(response, "Update bet")
        self.assertNotContains(response, "Place bet")

        self.client.post(
            reverse("tournament:open-biddings"),
            {
                "match_id": match_id,
                "action": "confirm",
                "home_score": "3",
                "away_score": "3",
            },
        )
        bet.refresh_from_db()
        self.assertEqual(bet.prediction, (3, 3))

        self.client.post(
            reverse("tournament:open-biddings"),
            {"match_id": match_id, "action": "cancel"},
        )
        self.assertFalse(Bet.objects.filter(pk=bet.pk).exists())

        response = self.client.get(reverse("tournament:open-biddings"))
        self.assertContains(response, "Place bet")
        self.assertNotContains(response, "Update bet")

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_invalid_predictions_are_rejected(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(now, [timedelta(hours=2)])
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        match_id = payload["matches"][0]["id"]

        invalid_scores = [
            ("", "1"),
            ("1", ""),
            ("-1", "1"),
            ("10", "1"),
            ("1.5", "1"),
            ("x", "1"),
        ]
        for home_score, away_score in invalid_scores:
            with self.subTest(home_score=home_score, away_score=away_score):
                self.client.post(
                    reverse("tournament:open-biddings"),
                    {
                        "match_id": match_id,
                        "action": "confirm",
                        "home_score": home_score,
                        "away_score": away_score,
                    },
                )
                self.assertFalse(Bet.objects.exists())

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_knockout_draw_prediction_is_disabled_and_rejected(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(now, [timedelta(hours=2)])
        payload["matches"][0]["stage"] = "LAST_32"
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        match_id = payload["matches"][0]["id"]

        response = self.client.get(reverse("tournament:open-biddings"))
        self.assertContains(response, 'data-knockout="true"')
        self.assertContains(response, "A knockout match prediction cannot be a draw.")

        response = self.client.post(
            reverse("tournament:open-biddings"),
            {
                "match_id": match_id,
                "action": "confirm",
                "home_score": "2",
                "away_score": "2",
            },
            follow=True,
        )

        self.assertFalse(Bet.objects.exists())
        self.assertContains(response, "A knockout match prediction cannot be a draw.")

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_group_stage_draw_prediction_remains_allowed(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(now, [timedelta(hours=2)])
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        match_id = payload["matches"][0]["id"]

        response = self.client.get(reverse("tournament:open-biddings"))
        self.assertContains(response, 'data-knockout="false"')

        self.client.post(
            reverse("tournament:open-biddings"),
            {
                "match_id": match_id,
                "action": "confirm",
                "home_score": "2",
                "away_score": "2",
            },
        )

        bet = Bet.objects.get(user=self.user, match_id=match_id)
        self.assertEqual(bet.prediction, (2, 2))

    @patch("tournament.views.get_snapshot")
    @patch("tournament.views.timezone.now")
    def test_deadline_is_enforced_on_create_and_cancel(
        self,
        now_mock,
        get_snapshot,
    ):
        now = self.betting_now()
        now_mock.return_value = now
        payload = self.betting_payload(now, [timedelta(minutes=20)])
        get_snapshot.return_value = SimpleNamespace(
            payload=payload,
            fetched_at=now,
            last_error="",
        )
        match_id = payload["matches"][0]["id"]

        self.client.post(
            reverse("tournament:open-biddings"),
            {
                "match_id": match_id,
                "action": "confirm",
                "home_score": "1",
                "away_score": "0",
            },
        )
        self.assertFalse(Bet.objects.exists())

        bet = Bet(user=self.user, match_id=match_id)
        bet.prediction = (1, 0)
        bet.save()
        self.client.post(
            reverse("tournament:open-biddings"),
            {"match_id": match_id, "action": "cancel"},
        )
        self.assertTrue(Bet.objects.filter(pk=bet.pk).exists())
