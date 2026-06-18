import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count
from django.shortcuts import render
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import Bet
from .outcomes import build_played_bids_data
from .services import (
    BET_OPEN_WINDOW,
    betting_deadline,
    betting_is_open,
    betting_matches,
    build_team_histories,
    build_group_tables,
    build_knockout_stages,
    build_rankings,
    build_schedule,
    calculate_settlements,
    get_snapshot,
    match_is_settled,
    match_by_id,
    nearest_future_match,
    schedule_mobile_header_state,
    team_history_key,
    team_world_rank,
)


@login_required
def index(request):
    return render(request, "tournament/index.html")


@login_required
def info(request):
    return render(request, "tournament/info.html")


@login_required
def groups(request):
    snapshot = get_snapshot()
    return render(
        request,
        "tournament/groups.html",
        {
            "groups": build_group_tables(snapshot.payload),
            "snapshot": snapshot,
        },
    )


@login_required
def knockouts(request):
    snapshot = get_snapshot()
    return render(
        request,
        "tournament/knockouts.html",
        {
            "stages": build_knockout_stages(snapshot.payload),
            "snapshot": snapshot,
        },
    )


@login_required
def schedules(request):
    snapshot = get_snapshot()
    now = timezone.now()
    matches = build_schedule(snapshot.payload)
    for match in matches:
        match["mobile_header_state"] = schedule_mobile_header_state(
            match["kickoff"],
            now,
        )
    return render(
        request,
        "tournament/schedules.html",
        {
            "matches": matches,
            "snapshot": snapshot,
        },
    )


@login_required
def rankings(request):
    return render(
        request,
        "tournament/rankings.html",
        {"rankings": build_rankings()},
    )


@login_required
def rules(request):
    return render(request, "tournament/rules.html")


@login_required
def outcomes(request):
    return render(request, "tournament/outcomes.html")


@login_required
def pending_bids(request):
    snapshot = get_snapshot()
    matches = {str(match["id"]): match for match in build_schedule(snapshot.payload)}
    all_match_ids = [int(match_id) for match_id in matches if match_id.isdigit()]
    bet_counts = {
        row["match_id"]: row["total"]
        for row in Bet.objects.filter(match_id__in=all_match_ids)
        .values("match_id")
        .annotate(total=Count("id"))
    }
    rows = []
    now = timezone.now()
    for bet in Bet.objects.filter(user=request.user).order_by("created_at", "pk"):
        match = matches.get(str(bet.match_id))
        if not match or bet.prediction is None:
            continue
        if match_is_settled(match):
            continue
        deadline = betting_deadline(match)
        rows.append(
            {
                "match": match,
                "home_prediction": bet.prediction[0],
                "away_prediction": bet.prediction[1],
                "jackpot": bet_counts.get(bet.match_id, 0) * 100,
                "deadline": deadline,
                "is_final": now >= deadline,
            }
        )
    rows.sort(key=lambda row: row["match"]["kickoff"])
    return render(
        request,
        "tournament/pending_bids.html",
        {"rows": rows, "snapshot": snapshot},
    )


@login_required
def _legacy_played_bids(request):
    snapshot = get_snapshot()
    bets = list(Bet.objects.select_related("user").order_by("created_at", "pk"))
    settlements = calculate_settlements(snapshot.payload, bets)

    users_by_id = {}
    for settlement in settlements:
        for participant in settlement["participants"]:
            users_by_id[participant["user"].pk] = participant["user"]
    users = sorted(users_by_id.values(), key=lambda user: user.nickname.casefold())

    summary_by_user = {
        user.pk: {
            "user": user,
            "display_nickname": (
                f"{user.nickname[:7]}..." if len(user.nickname) > 10 else user.nickname
            ),
            "number_of_bets": 0,
            "number_of_wins": 0,
            "number_of_second_prize_wins": 0,
            "points_balance": 0,
        }
        for user in users
    }
    detailed_rows = []
    for settlement in settlements:
        participants = {
            participant["user"].pk: participant
            for participant in settlement["participants"]
        }
        cells = []
        for user in users:
            participant = participants.get(user.pk)
            if participant:
                summary = summary_by_user[user.pk]
                summary["number_of_bets"] += 1
                summary["number_of_wins"] += int(participant["is_winner"])
                summary["number_of_second_prize_wins"] += int(
                    participant["is_second_prize_winner"]
                )
                summary["points_balance"] += participant["balance"]
                cells.append(
                    {
                        **participant,
                        "did_bet": True,
                        "prediction_text": (
                            f"{participant['prediction'][0]} : "
                            f"{participant['prediction'][1]}"
                        ),
                    }
                )
            else:
                cells.append(
                    {
                        "user": user,
                        "did_bet": False,
                        "bet_price": 0,
                        "win_points": 0,
                        "second_prize_points": 0,
                        "returned_points": 0,
                        "balance": 0,
                        "prediction_text": "–",
                    }
                )
        current_user_cell = next(
            (cell for cell in cells if cell["user"].pk == request.user.pk),
            None,
        )
        detailed_rows.append(
            {
                **settlement,
                "cells": cells,
                "current_user_did_bet": bool(
                    current_user_cell and current_user_cell["did_bet"]
                ),
                "current_user_balance": (
                    current_user_cell["balance"] if current_user_cell else 0
                ),
            }
        )

    summaries = list(summary_by_user.values())
    summary_lines = [
        {
            "label": "Number of bets",
            "values": [summary["number_of_bets"] for summary in summaries],
        },
        {
            "label": "Number of wins",
            "values": [summary["number_of_wins"] for summary in summaries],
        },
        {
            "label": "Number of second-prize wins",
            "values": [
                summary["number_of_second_prize_wins"] for summary in summaries
            ],
        },
        {
            "label": "Points balance",
            "values": [summary["points_balance"] for summary in summaries],
            "is_balance": True,
        },
    ]
    return render(
        request,
        "tournament/played_bids.html",
        {
            "users": users,
            "summaries": summaries,
            "summary_lines": summary_lines,
            "settlements": detailed_rows,
            "snapshot": snapshot,
            "preferred_table_width": 320 + len(users) * 105,
        },
    )


@login_required
def played_bids(request):
    return render(
        request,
        "tournament/played_bids.html",
        build_played_bids_data(request.user, snapshot=get_snapshot()),
    )


@login_required
def open_biddings(request):
    snapshot = get_snapshot()

    if request.method == "POST":
        action = request.POST.get("action")
        match = match_by_id(snapshot.payload, request.POST.get("match_id"))
        if match is None:
            messages.error(request, _("This match is no longer available for betting."))
            return redirect("tournament:open-biddings")

        now = timezone.now()
        if not betting_is_open(match, now):
            messages.error(
                request,
                _(
                    "This bet can no longer be placed, altered, or cancelled because "
                    "the betting deadline has passed."
                ),
            )
            return redirect("tournament:open-biddings")

        with transaction.atomic():
            existing = Bet.objects.select_for_update().filter(
                user=request.user,
                match_id=match["id"],
            ).first()
            if not betting_is_open(match, timezone.now()):
                messages.error(
                    request,
                    _(
                        "This bet can no longer be placed, altered, or cancelled because "
                        "the betting deadline has passed."
                    ),
                )
                return redirect("tournament:open-biddings")

            if action == "cancel":
                if existing:
                    existing.delete()
                    messages.success(request, _("Your bet has been cancelled."))
                else:
                    messages.error(request, _("No existing bet was found to cancel."))
                return redirect("tournament:open-biddings")

            if action != "confirm":
                messages.error(request, _("Unknown betting action."))
                return redirect("tournament:open-biddings")

            home_score = request.POST.get("home_score", "")
            away_score = request.POST.get("away_score", "")
            if not re.fullmatch(r"[0-9]", home_score) or not re.fullmatch(
                r"[0-9]", away_score
            ):
                messages.error(
                    request,
                    _("Enter a complete score using whole numbers from 0 to 9."),
                )
                return redirect("tournament:open-biddings")

            if match["is_knockout"] and home_score == away_score:
                messages.error(
                    request,
                    _("A knockout match prediction cannot be a draw."),
                )
                return redirect("tournament:open-biddings")

            bet = existing or Bet(user=request.user, match_id=match["id"])
            bet.prediction = (int(home_score), int(away_score))
            bet.save()
            messages.success(
                request,
                _("Your bet has been updated.")
                if existing
                else _("Your bet has been placed."),
            )
            return redirect("tournament:open-biddings")

    now = timezone.now()
    matches = betting_matches(snapshot.payload, now)
    visible_team_keys = {
        team_history_key(team)
        for match in matches
        for team in (match["home"], match["away"])
    }
    team_histories = {
        key: history
        for key, history in build_team_histories(snapshot.payload, now).items()
        if key in visible_team_keys
    }
    match_ids = [match["id"] for match in matches]
    existing_bets = {
        bet.match_id: bet
        for bet in Bet.objects.filter(
            user=request.user,
            match_id__in=match_ids,
        )
    }
    bet_counts = {
        row["match_id"]: row["total"]
        for row in Bet.objects.filter(match_id__in=match_ids)
        .values("match_id")
        .annotate(total=Count("id"))
    }
    cards = []
    for match in matches:
        bet = existing_bets.get(match["id"])
        prediction = bet.prediction if bet else None
        has_bet = prediction is not None
        friend_count = max(bet_counts.get(match["id"], 0) - int(has_bet), 0)
        cards.append(
            {
                **match,
                "deadline": betting_deadline(match),
                "is_open": betting_is_open(match, now),
                "home_prediction": prediction[0] if prediction else "",
                "away_prediction": prediction[1] if prediction else "",
                "has_bet": has_bet,
                "friend_bet_count": friend_count,
                "home_history_key": team_history_key(match["home"]),
                "away_history_key": team_history_key(match["away"]),
                "home_world_rank": team_world_rank(match["home"]),
                "away_world_rank": team_world_rank(match["away"]),
            }
        )

    nearest = nearest_future_match(snapshot.payload, now) if not cards else None
    if nearest:
        nearest["betting_opens"] = nearest["kickoff"] - BET_OPEN_WINDOW

    return render(
        request,
        "tournament/open_biddings.html",
        {
            "cards": cards,
            "nearest": nearest,
            "snapshot": snapshot,
            "show_placed_bets": request.GET.get("bets") == "placed",
            "team_histories": team_histories,
        },
    )
