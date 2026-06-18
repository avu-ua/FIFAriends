import json
import re
import unicodedata
from datetime import datetime, time, timedelta, timezone as datetime_timezone
from functools import lru_cache
from importlib.resources import files
from zoneinfo import ZoneInfo
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from .models import CompetitionRefreshAttempt, CompetitionSnapshot


SNAPSHOT_KEY = "world-cup-2026"
CACHE_LIFETIME = timedelta(hours=1)
REFRESH_TIMEOUT = timedelta(minutes=5)
REFRESH_LIMIT = 10
REFRESH_LIMIT_WINDOW = timedelta(hours=1)
BET_OPEN_WINDOW = timedelta(hours=144)
BET_DEADLINE_OFFSET = timedelta(minutes=30)
GROUP_NAMES = [f"GROUP_{letter}" for letter in "ABCDEFGHIJKL"]
KNOCKOUT_STAGES = (
    ("LAST_32", gettext_lazy("Round of 32")),
    ("LAST_16", gettext_lazy("Round of 16")),
    ("QUARTER_FINALS", gettext_lazy("Quarter-finals")),
    ("SEMI_FINALS", gettext_lazy("Semi-finals")),
    ("THIRD_PLACE", gettext_lazy("Play-off for third place")),
    ("FINAL", gettext_lazy("Final")),
)
KNOCKOUT_STAGE_CODES = {stage for stage, _label in KNOCKOUT_STAGES}
FINISHED_STATUSES = {"FINISHED", "AWARDED"}
REFUNDED_STATUSES = {"CANCELLED"}
ZURICH_TIMEZONE = ZoneInfo("Europe/Zurich")
STAGE_LABELS = {
    "LAST_32": gettext_lazy("Round of 32"),
    "LAST_16": gettext_lazy("Round of 16"),
    "QUARTER_FINALS": gettext_lazy("Quarter-final"),
    "SEMI_FINALS": gettext_lazy("Semi-final"),
    "THIRD_PLACE": gettext_lazy("Play-off for third place"),
    "FINAL": gettext_lazy("Final"),
}
VENUE_COUNTRIES = {
    "azteca": "Mexico",
    "akron": "Mexico",
    "bbva": "Mexico",
    "guadalajara": "Mexico",
    "monterrey": "Mexico",
    "mexico city": "Mexico",
    "toronto": "Canada",
    "bmo field": "Canada",
    "bc place": "Canada",
    "vancouver": "Canada",
    "atlanta": "USA",
    "boston": "USA",
    "dallas": "USA",
    "houston": "USA",
    "kansas city": "USA",
    "los angeles": "USA",
    "miami": "USA",
    "new york": "USA",
    "new jersey": "USA",
    "east rutherford": "USA",
    "philadelphia": "USA",
    "san francisco": "USA",
    "santa clara": "USA",
    "seattle": "USA",
    "foxborough": "USA",
    "inglewood": "USA",
    "arlington": "USA",
    "metlife": "USA",
    "sofi": "USA",
    "gillette": "USA",
    "hard rock": "USA",
    "lincoln financial": "USA",
    "lumen": "USA",
    "levi": "USA",
    "arrowhead": "USA",
    "nrg": "USA",
    "mercedes-benz": "USA",
    "at&t": "USA",
}


class FootballDataError(Exception):
    pass


class RefreshRateLimitError(Exception):
    pass


class RefreshInProgressError(Exception):
    pass


def refresh_limit_status(now=None):
    now = now or timezone.now()
    window_start = now - REFRESH_LIMIT_WINDOW
    attempts = CompetitionRefreshAttempt.objects.filter(
        started_at__gt=window_start
    ).order_by("started_at")
    count = attempts.count()
    oldest = attempts.first()
    return {
        "count": count,
        "limit": REFRESH_LIMIT,
        "allowed": count < REFRESH_LIMIT,
        "available_at": (
            oldest.started_at + REFRESH_LIMIT_WINDOW
            if count >= REFRESH_LIMIT and oldest
            else None
        ),
    }


def _fetch_competition_resource(resource):
    if not settings.FOOTBALL_DATA_API_TOKEN:
        raise FootballDataError("FOOTBALL_DATA_API_TOKEN is not configured.")

    query = urlencode({"season": settings.FOOTBALL_DATA_SEASON})
    url = f"{settings.FOOTBALL_DATA_API_URL}/competitions/WC/{resource}?{query}"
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


def _fetch_matches():
    return _fetch_competition_resource("matches")


def _fetch_standings():
    return _fetch_competition_resource("standings")


def refresh_snapshot(force=False, source="scheduled"):
    now = timezone.now()
    with transaction.atomic():
        snapshot, created = CompetitionSnapshot.objects.select_for_update().get_or_create(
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
        if refresh_running:
            if force:
                raise RefreshInProgressError("A data update is already in progress.")
            return snapshot
        if attempted_recently and not force:
            return snapshot
        limit_status = refresh_limit_status(now)
        if not limit_status["allowed"]:
            raise RefreshRateLimitError(
                "The maximum of 10 data updates within one hour has been reached."
            )
        CompetitionRefreshAttempt.objects.create(source=source)
        snapshot.last_attempt_at = now
        snapshot.refresh_started_at = now
        snapshot.save(update_fields=["last_attempt_at", "refresh_started_at"])

    try:
        payload = dict(_fetch_matches())
    except FootballDataError as exc:
        CompetitionSnapshot.objects.filter(pk=snapshot.pk).update(
            refresh_started_at=None,
            last_error=str(exc),
        )
    else:
        try:
            standings_payload = _fetch_standings()
        except FootballDataError:
            previous_standings = (
                snapshot.payload.get("officialStandings")
                if isinstance(snapshot.payload, dict)
                else None
            )
            if previous_standings:
                payload["officialStandings"] = previous_standings
        else:
            payload["officialStandings"] = standings_payload
        CompetitionSnapshot.objects.filter(pk=snapshot.pk).update(
            payload=payload,
            fetched_at=timezone.now(),
            refresh_started_at=None,
            last_error="",
        )
    return CompetitionSnapshot.objects.get(pk=snapshot.pk)


def get_snapshot():
    snapshot, created = CompetitionSnapshot.objects.get_or_create(key=SNAPSHOT_KEY)
    return snapshot


def _safe_crest(value):
    if isinstance(value, str) and value.startswith(
        "https://crests.football-data.org/"
    ):
        return value
    return ""


def _normalize_team_name(value):
    value = unicodedata.normalize("NFKD", value or "")
    value = value.encode("ascii", "ignore").decode().casefold()
    value = re.sub(r"[^a-z0-9]", "", value)
    aliases = {
        "bosniaandherzegovina": "bosniaherzegovina",
        "bosniah": "bosniaherzegovina",
        "capeverde": "capeverdeislands",
        "cotedivoire": "ivorycoast",
        "czechia": "czechrepublic",
        "drcongo": "congodr",
        "korea": "southkorea",
        "korearepublic": "southkorea",
        "turkiye": "turkey",
        "usa": "unitedstates",
    }
    return aliases.get(value, value)


@lru_cache(maxsize=1)
def _team_flags():
    source = files("tournament.data").joinpath("world_cup_2026_flags.json")
    raw_mapping = json.loads(source.read_text(encoding="utf-8"))
    mapping = {}
    for name, data in raw_mapping.items():
        mapping[_normalize_team_name(name)] = data
        mapping[_normalize_team_name(data["country"])] = data
    return mapping


def _flag_url(team_name):
    data = _team_flags().get(_normalize_team_name(team_name))
    return data["small"] if data else ""


@lru_cache(maxsize=1)
def build_rankings():
    source = files("tournament.data").joinpath("world_cup_2026_rankings.json")
    rows = json.loads(source.read_text(encoding="utf-8"))
    return [{**row, "crest": _flag_url(row["team"])} for row in rows]


@lru_cache(maxsize=1)
def _rankings_by_team():
    return {
        _normalize_team_name(row["team"]): row["rank"]
        for row in build_rankings()
    }


def team_world_rank(team):
    return _rankings_by_team().get(_normalize_team_name(team["name"]))


def _team(team):
    team = team or {}
    name = team.get("shortName") or team.get("name") or "TBD"
    return {
        "id": team.get("id"),
        "name": name,
        "crest": _flag_url(name) or _safe_crest(team.get("crest")),
        "tla": team.get("tla") or "",
    }


def _score(match):
    score = match.get("score") or {}
    full_time = score.get("fullTime") or {}
    return full_time.get("home"), full_time.get("away"), score.get("winner")


def build_group_tables(payload):
    official_groups = _official_group_tables(payload)
    calculated_groups = _calculated_group_tables(payload)
    return [
        official_groups.get(group["code"], group)
        for group in calculated_groups
    ]


def _official_group_tables(payload):
    if not isinstance(payload, dict):
        return {}
    standings_payload = payload.get("officialStandings")
    if not isinstance(standings_payload, dict):
        return {}

    result = {}
    for standing in standings_payload.get("standings", []):
        group_name = standing.get("group")
        if (
            standing.get("stage") != "GROUP_STAGE"
            or standing.get("type") != "TOTAL"
            or group_name not in GROUP_NAMES
        ):
            continue

        rows = []
        for entry in standing.get("table", []):
            team = _team(entry.get("team"))
            goals_for = entry.get("goalsFor") or 0
            goals_against = entry.get("goalsAgainst") or 0
            rows.append(
                {
                    **team,
                    "position": entry.get("position"),
                    "played": entry.get("playedGames") or 0,
                    "won": entry.get("won") or 0,
                    "draw": entry.get("draw") or 0,
                    "lost": entry.get("lost") or 0,
                    "points": entry.get("points") or 0,
                    "goals_for": goals_for,
                    "goals_against": goals_against,
                    "goal_difference": (
                        entry.get("goalDifference")
                        if entry.get("goalDifference") is not None
                        else goals_for - goals_against
                    ),
                }
            )
        if not rows:
            continue
        rows.sort(
            key=lambda row: (
                row["position"] is None,
                row["position"] if row["position"] is not None else 0,
            )
        )
        result[group_name] = {
            "code": group_name,
            "name": _("Group %(letter)s") % {"letter": group_name[-1]},
            "teams": rows,
        }
    return result


def _calculated_group_tables(payload):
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

        home_score, away_score, winner = _score(match)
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
                "name": _("Group %(letter)s") % {"letter": group_name[-1]},
                "teams": rows,
            }
        )
    return result


def build_knockout_stages(payload):
    matches = payload.get("matches", []) if isinstance(payload, dict) else []
    grouped = {stage: [] for stage, label in KNOCKOUT_STAGES}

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


def _stage_label(match):
    group = match.get("group") or ""
    if group.startswith("GROUP_"):
        return _("Group %(letter)s") % {"letter": group[-1]}
    return STAGE_LABELS.get(
        match.get("stage"),
        (match.get("stage") or _("Stage to be confirmed")).replace("_", " ").title(),
    )


def _host_country(match, venue):
    normalized_venue = venue.casefold()
    for marker, country in VENUE_COUNTRIES.items():
        if marker in normalized_venue:
            return country
    area_name = (match.get("area") or {}).get("name")
    if area_name in {"Canada", "Mexico", "United States", "USA"}:
        return "USA" if area_name in {"United States", "USA"} else area_name
    return _("To be confirmed")


@lru_cache(maxsize=1)
def _venue_fallbacks():
    source = files("tournament.data").joinpath("world_cup_2026_venues.json")
    records = json.loads(source.read_text(encoding="utf-8"))
    by_kickoff = {}
    for record in records:
        kickoff = parse_datetime(record["kickoff"])
        if kickoff is None:
            continue
        key = kickoff.astimezone(ZURICH_TIMEZONE).strftime("%Y-%m-%d %H:%M")
        by_kickoff.setdefault(key, []).append(record)
    return by_kickoff


def _fallback_venue(kickoff, home, away):
    key = kickoff.astimezone(ZURICH_TIMEZONE).strftime("%Y-%m-%d %H:%M")
    candidates = _venue_fallbacks().get(key, [])
    home_name = _normalize_team_name(home["name"])
    away_name = _normalize_team_name(away["name"])
    for candidate in candidates:
        if (
            _normalize_team_name(candidate["home"]) == home_name
            and _normalize_team_name(candidate["away"]) == away_name
        ):
            return candidate
    if len(candidates) == 1:
        return candidates[0]
    return None


def build_schedule(payload):
    matches = payload.get("matches", []) if isinstance(payload, dict) else []
    result = []

    for match in matches:
        utc_date = parse_datetime(match.get("utcDate") or "")
        if utc_date is None:
            continue
        if timezone.is_naive(utc_date):
            utc_date = timezone.make_aware(utc_date, datetime_timezone.utc)
        kickoff = utc_date.astimezone(ZURICH_TIMEZONE)
        home_score, away_score, winner = _score(match)
        has_result = (
            match.get("status") in FINISHED_STATUSES
            and home_score is not None
            and away_score is not None
        )
        home = _team(match.get("homeTeam"))
        away = _team(match.get("awayTeam"))
        fallback = _fallback_venue(kickoff, home, away)
        api_venue = (match.get("venue") or "").strip()
        venue = api_venue or (
            fallback["stadium"] if fallback else _("Stadium to be confirmed")
        )
        host_country = (
            _host_country(match, api_venue)
            if api_venue
            else fallback["country"] if fallback else _("To be confirmed")
        )
        result.append(
            {
                "id": match.get("id") or f"{match.get('utcDate')}-{home['name']}",
                "stage": _stage_label(match),
                "is_knockout": match.get("stage") in KNOCKOUT_STAGE_CODES,
                "kickoff": kickoff,
                "host_country": host_country,
                "venue": venue,
                "home": home,
                "away": away,
                "home_score": home_score if has_result else None,
                "away_score": away_score if has_result else None,
                "settlement_home_score": home_score if has_result else None,
                "settlement_away_score": away_score if has_result else None,
                "home_winner": has_result and winner == "HOME_TEAM",
                "away_winner": has_result and winner == "AWAY_TEAM",
                "status": match.get("status") or "",
                "is_refunded": match.get("status") in REFUNDED_STATUSES,
            }
        )

    result.sort(key=lambda match: match["kickoff"])
    return result


def team_history_key(team):
    if team["id"] is not None:
        return f"id-{team['id']}"
    return f"team-{_normalize_team_name(team['tla'] or team['name'])}"


def build_team_histories(payload, now=None):
    now = now or timezone.now()
    histories = {}

    for match in build_schedule(payload):
        if (
            match["kickoff"] > now
            or match["home_score"] is None
            or match["away_score"] is None
        ):
            continue

        perspectives = (
            (
                match["home"],
                match["home_score"],
                match["away"],
                match["away_score"],
            ),
            (
                match["away"],
                match["away_score"],
                match["home"],
                match["home_score"],
            ),
        )
        for team, team_score, rival, rival_score in perspectives:
            key = team_history_key(team)
            history = histories.setdefault(
                key,
                {
                    "name": team["name"],
                    "matches": [],
                },
            )
            history["matches"].append(
                {
                    "kickoff": match["kickoff"].isoformat(),
                    "team": {
                        "tla": team["tla"] or "TBD",
                        "crest": team["crest"],
                        "score": team_score,
                    },
                    "rival": {
                        "tla": rival["tla"] or "TBD",
                        "crest": rival["crest"],
                        "score": rival_score,
                    },
                }
            )

    for history in histories.values():
        history["matches"].sort(
            key=lambda item: item["kickoff"],
            reverse=True,
        )
    return histories


def schedule_mobile_header_state(kickoff, now=None):
    now = now or timezone.now()
    if kickoff < now:
        return "past"

    zurich_now = now.astimezone(ZURICH_TIMEZONE)
    next_day = zurich_now.date() + timedelta(days=1)
    near_term_cutoff = datetime.combine(
        next_day,
        time(hour=11),
        tzinfo=ZURICH_TIMEZONE,
    )
    return "soon" if kickoff <= near_term_cutoff else "future"


def betting_matches(payload, now=None):
    now = now or timezone.now()
    latest = now + BET_OPEN_WINDOW
    return [
        match
        for match in build_schedule(payload)
        if match["kickoff"] <= latest and not match_is_settled(match)
    ]


def match_is_settled(match):
    return (
        match["settlement_home_score"] is not None
        and match["settlement_away_score"] is not None
    ) or match["is_refunded"]


def nearest_future_match(payload, now=None):
    now = now or timezone.now()
    return next(
        (
            match
            for match in build_schedule(payload)
            if match["kickoff"] > now
        ),
        None,
    )


def betting_deadline(match):
    return match["kickoff"] - BET_DEADLINE_OFFSET


def betting_is_open(match, now=None):
    now = now or timezone.now()
    return (
        now >= match["kickoff"] - BET_OPEN_WINDOW
        and now < betting_deadline(match)
    )


def match_by_id(payload, match_id):
    return next(
        (
            match
            for match in build_schedule(payload)
            if str(match["id"]) == str(match_id)
        ),
        None,
    )


def _allocate_integer_points(total, bets):
    ordered = sorted(bets, key=lambda bet: (bet.created_at, bet.pk))
    if not ordered:
        return {}
    share, remainder = divmod(total, len(ordered))
    return {
        bet.pk: share + int(index < remainder)
        for index, bet in enumerate(ordered)
    }


def _is_second_prize_v1(prediction, home_score, away_score):
    predicted_home, predicted_away = prediction
    if home_score > away_score:
        return predicted_home > predicted_away and predicted_home == home_score
    if away_score > home_score:
        return predicted_away > predicted_home and predicted_away == away_score
    return False


def _is_second_prize_v2(prediction, home_score, away_score):
    predicted_home, predicted_away = prediction
    if predicted_home > predicted_away:
        return predicted_home == home_score and home_score >= away_score
    if predicted_away > predicted_home:
        return predicted_away == away_score and away_score >= home_score
    return False


def _is_second_prize_v3(prediction, home_score, away_score):
    predicted_home, predicted_away = prediction
    if home_score > away_score:
        return predicted_home > predicted_away and predicted_home == home_score
    if away_score > home_score:
        return predicted_away > predicted_home and predicted_away == away_score
    return predicted_home == predicted_away


def _is_fallback_prize_v3(prediction, home_score, away_score):
    predicted_home, predicted_away = prediction
    if home_score > away_score:
        return predicted_home > predicted_away
    if away_score > home_score:
        return predicted_away > predicted_home
    if predicted_home > predicted_away:
        return predicted_home == home_score
    if predicted_away > predicted_home:
        return predicted_away == away_score
    return False


def _rule_cutoff_applies(match, setting_name):
    configured_cutoff = getattr(settings, setting_name).strip()
    if not configured_cutoff:
        return False
    cutoff = parse_datetime(configured_cutoff)
    if cutoff is None:
        raise ValueError(f"{setting_name} must be a valid ISO 8601 datetime.")
    if timezone.is_naive(cutoff):
        cutoff = timezone.make_aware(cutoff, datetime_timezone.utc)
    return betting_deadline(match) >= cutoff


def _second_prize_rule_v2_applies(match):
    return _rule_cutoff_applies(match, "SECOND_PRIZE_RULE_V2_CUTOFF")


def _second_prize_rule_v3_applies(match):
    return _rule_cutoff_applies(match, "SECOND_PRIZE_RULE_V3_CUTOFF")


def calculate_settlements(payload, bets):
    matches = {str(match["id"]): match for match in build_schedule(payload)}
    bets_by_match = {}
    for bet in bets:
        if bet.prediction is not None:
            bets_by_match.setdefault(str(bet.match_id), []).append(bet)

    settlements = []
    for match_id, match in matches.items():
        has_result = (
            match["settlement_home_score"] is not None
            and match["settlement_away_score"] is not None
        )
        if not has_result and not match["is_refunded"]:
            continue
        match_bets = bets_by_match.get(match_id, [])

        participants = []
        by_bet_id = {}
        for bet in sorted(match_bets, key=lambda item: (item.created_at, item.pk)):
            participant = {
                "bet": bet,
                "user": bet.user,
                "prediction": bet.prediction,
                "bet_price": -100,
                "win_points": 0,
                "second_prize_points": 0,
                "returned_points": 0,
                "balance": -100,
                "is_winner": False,
                "is_second_prize_winner": False,
            }
            participants.append(participant)
            by_bet_id[bet.pk] = participant

        pot = len(match_bets) * 100
        if match["is_refunded"]:
            returned = _allocate_integer_points(pot, match_bets)
            for bet_id, points in returned.items():
                by_bet_id[bet_id]["returned_points"] = points
        else:
            home_score = match["settlement_home_score"]
            away_score = match["settlement_away_score"]
            exact_winners = [
                bet for bet in match_bets if bet.prediction == (home_score, away_score)
            ]
            if exact_winners:
                winnings = _allocate_integer_points(pot, exact_winners)
                for bet_id, points in winnings.items():
                    by_bet_id[bet_id]["win_points"] = points
                    by_bet_id[bet_id]["is_winner"] = True
            else:
                fallback_prize_rule = None
                if _second_prize_rule_v3_applies(match):
                    second_prize_rule = _is_second_prize_v3
                    fallback_prize_rule = _is_fallback_prize_v3
                elif _second_prize_rule_v2_applies(match):
                    second_prize_rule = _is_second_prize_v2
                else:
                    second_prize_rule = _is_second_prize_v1
                second_winners = [
                    bet
                    for bet in match_bets
                    if second_prize_rule(
                        bet.prediction,
                        home_score,
                        away_score,
                    )
                ]
                if second_winners:
                    second_pool = pot // 2
                    returned_pool = pot - second_pool
                    second_prizes = _allocate_integer_points(
                        second_pool,
                        second_winners,
                    )
                    returned = _allocate_integer_points(returned_pool, match_bets)
                    for bet_id, points in second_prizes.items():
                        by_bet_id[bet_id]["second_prize_points"] = points
                        by_bet_id[bet_id]["is_second_prize_winner"] = True
                    for bet_id, points in returned.items():
                        by_bet_id[bet_id]["returned_points"] = points
                elif fallback_prize_rule:
                    fallback_winners = [
                        bet
                        for bet in match_bets
                        if fallback_prize_rule(
                            bet.prediction,
                            home_score,
                            away_score,
                        )
                    ]
                    if fallback_winners:
                        fallback_pool = pot // 2
                        returned_pool = pot - fallback_pool
                        fallback_prizes = _allocate_integer_points(
                            fallback_pool,
                            fallback_winners,
                        )
                        returned = _allocate_integer_points(returned_pool, match_bets)
                        for bet_id, points in fallback_prizes.items():
                            by_bet_id[bet_id]["second_prize_points"] = points
                            by_bet_id[bet_id]["is_second_prize_winner"] = True
                        for bet_id, points in returned.items():
                            by_bet_id[bet_id]["returned_points"] = points
                    else:
                        returned = _allocate_integer_points(pot, match_bets)
                        for bet_id, points in returned.items():
                            by_bet_id[bet_id]["returned_points"] = points
                else:
                    returned = _allocate_integer_points(pot, match_bets)
                    for bet_id, points in returned.items():
                        by_bet_id[bet_id]["returned_points"] = points

        for participant in participants:
            participant["balance"] = (
                participant["bet_price"]
                + participant["win_points"]
                + participant["second_prize_points"]
                + participant["returned_points"]
            )

        settlements.append(
            {
                "match": match,
                "participants": participants,
                "pot": pot,
                "is_refunded": match["is_refunded"],
            }
        )

    settlements.sort(key=lambda item: item["match"]["kickoff"], reverse=True)
    return settlements
