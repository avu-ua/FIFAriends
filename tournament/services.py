import json
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import CompetitionSnapshot


SNAPSHOT_KEY = "world-cup-2026"
CACHE_LIFETIME = timedelta(hours=1)
REFRESH_TIMEOUT = timedelta(minutes=5)
GROUP_NAMES = [f"GROUP_{letter}" for letter in "ABCDEFGHIJKL"]
KNOCKOUT_STAGES = (
    ("LAST_32", "Round of 32"),
    ("LAST_16", "Round of 16"),
    ("QUARTER_FINALS", "Quarter-finals"),
    ("SEMI_FINALS", "Semi-finals"),
    ("THIRD_PLACE", "Play-off for third place"),
    ("FINAL", "Final"),
)
FINISHED_STATUSES = {"FINISHED", "AWARDED"}


class FootballDataError(Exception):
    pass


def _fetch_matches():
    if not settings.FOOTBALL_DATA_API_TOKEN:
        raise FootballDataError("FOOTBALL_DATA_API_TOKEN is not configured.")

    query = urlencode({"season": settings.FOOTBALL_DATA_SEASON})
    url = f"{settings.FOOTBALL_DATA_API_URL}/competitions/WC/matches?{query}"
    request = Request(
        url,
        headers={
            "X-Auth-Token": settings.FOOTBALL_DATA_API_TOKEN,
            "Accept": "application/json",
            "User-Agent": "FIFAriends/1.0",
        },
    )
    try:
        with urlopen(request, timeout=15) as response:
            return json.load(response)
    except HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode()).get("message", "")
        except (ValueError, UnicodeDecodeError):
            detail = ""
        message = f"football-data.org returned HTTP {exc.code}."
        if detail:
            message = f"{message} {detail}"
        raise FootballDataError(message) from exc
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise FootballDataError("Could not retrieve World Cup data.") from exc


def refresh_snapshot(force=False):
    now = timezone.now()
    with transaction.atomic():
        snapshot, _ = CompetitionSnapshot.objects.select_for_update().get_or_create(
            key=SNAPSHOT_KEY
        )
        attempted_recently = (
            snapshot.last_attempt_at
            and now - snapshot.last_attempt_at < CACHE_LIFETIME
        )
        refresh_running = (
            snapshot.refresh_started_at
            and now - snapshot.refresh_started_at < REFRESH_TIMEOUT
        )
        if not force and (attempted_recently or refresh_running):
            return snapshot
        snapshot.last_attempt_at = now
        snapshot.refresh_started_at = now
        snapshot.save(update_fields=["last_attempt_at", "refresh_started_at"])

    try:
        payload = _fetch_matches()
    except FootballDataError as exc:
        CompetitionSnapshot.objects.filter(pk=snapshot.pk).update(
            refresh_started_at=None,
            last_error=str(exc),
        )
    else:
        CompetitionSnapshot.objects.filter(pk=snapshot.pk).update(
            payload=payload,
            fetched_at=timezone.now(),
            refresh_started_at=None,
            last_error="",
        )
    return CompetitionSnapshot.objects.get(pk=snapshot.pk)


def get_snapshot():
    return refresh_snapshot(force=False)


def _safe_crest(value):
    if isinstance(value, str) and value.startswith(
        "https://crests.football-data.org/"
    ):
        return value
    return ""


def _team(team):
    team = team or {}
    return {
        "id": team.get("id"),
        "name": team.get("shortName") or team.get("name") or "To be determined",
        "crest": _safe_crest(team.get("crest")),
        "tla": team.get("tla") or "",
    }


def _score(match):
    score = match.get("score") or {}
    full_time = score.get("fullTime") or {}
    return full_time.get("home"), full_time.get("away"), score.get("winner")


def build_group_tables(payload):
    groups = {name: {} for name in GROUP_NAMES}
    matches = payload.get("matches", []) if isinstance(payload, dict) else []

    for match in matches:
        group_name = match.get("group")
        if match.get("stage") != "GROUP_STAGE" or group_name not in groups:
            continue

        home = _team(match.get("homeTeam"))
        away = _team(match.get("awayTeam"))
        for team in (home, away):
            if team["id"] is not None:
                groups[group_name].setdefault(
                    team["id"],
                    {
                        **team,
                        "played": 0,
                        "won": 0,
                        "draw": 0,
                        "lost": 0,
                        "points": 0,
                        "goals_for": 0,
                        "goals_against": 0,
                    },
                )

        home_score, away_score, _ = _score(match)
        if (
            match.get("status") not in FINISHED_STATUSES
            or home["id"] is None
            or away["id"] is None
            or home_score is None
            or away_score is None
        ):
            continue

        home_row = groups[group_name][home["id"]]
        away_row = groups[group_name][away["id"]]
        home_row["played"] += 1
        away_row["played"] += 1
        home_row["goals_for"] += home_score
        home_row["goals_against"] += away_score
        away_row["goals_for"] += away_score
        away_row["goals_against"] += home_score

        if home_score > away_score:
            home_row["won"] += 1
            home_row["points"] += 3
            away_row["lost"] += 1
        elif away_score > home_score:
            away_row["won"] += 1
            away_row["points"] += 3
            home_row["lost"] += 1
        else:
            home_row["draw"] += 1
            away_row["draw"] += 1
            home_row["points"] += 1
            away_row["points"] += 1

    result = []
    for group_name in GROUP_NAMES:
        rows = list(groups[group_name].values())
        for row in rows:
            row["goal_difference"] = row["goals_for"] - row["goals_against"]
        rows.sort(
            key=lambda row: (
                -row["points"],
                -row["goal_difference"],
                -row["goals_for"],
                row["name"],
            )
        )
        result.append(
            {
                "code": group_name,
                "name": f"Group {group_name[-1]}",
                "teams": rows,
            }
        )
    return result


def build_knockout_stages(payload):
    matches = payload.get("matches", []) if isinstance(payload, dict) else []
    grouped = {stage: [] for stage, _ in KNOCKOUT_STAGES}

    for match in matches:
        stage = match.get("stage")
        if stage not in grouped:
            continue
        home_score, away_score, winner = _score(match)
        grouped[stage].append(
            {
                "id": match.get("id"),
                "utc_date": match.get("utcDate"),
                "home": _team(match.get("homeTeam")),
                "away": _team(match.get("awayTeam")),
                "home_score": home_score if home_score is not None else "?",
                "away_score": away_score if away_score is not None else "?",
                "home_winner": winner == "HOME_TEAM",
                "away_winner": winner == "AWAY_TEAM",
            }
        )

    result = []
    for stage, label in KNOCKOUT_STAGES:
        grouped[stage].sort(key=lambda match: match["utc_date"] or "")
        result.append({"code": stage, "name": label, "matches": grouped[stage]})
    return result
