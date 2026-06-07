import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count
from django.shortcuts import render
from django.shortcuts import redirect
from django.utils import timezone

from .models import Bet
from .services import (
    BET_OPEN_WINDOW,
    betting_deadline,
    betting_is_open,
    betting_matches,
    build_group_tables,
    build_knockout_stages,
    build_schedule,
    get_snapshot,
    match_by_id,
    nearest_future_match,
)


@login_required
def index(request):
    return render(request, "tournament/index.html")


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
    return render(
        request,
        "tournament/schedules.html",
        {
            "matches": build_schedule(snapshot.payload),
            "snapshot": snapshot,
        },
    )


@login_required
def rules(request):
    return render(request, "tournament/rules.html")


@login_required
def open_biddings(request):
    snapshot = get_snapshot()

    if request.method == "POST":
        action = request.POST.get("action")
        match = match_by_id(snapshot.payload, request.POST.get("match_id"))
        if match is None:
            messages.error(request, "This match is no longer available for betting.")
            return redirect("tournament:open-biddings")

        now = timezone.now()
        if not betting_is_open(match, now):
            messages.error(
                request,
                "This bet can no longer be placed, altered, or cancelled because "
                "the betting deadline has passed.",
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
                    "This bet can no longer be placed, altered, or cancelled because "
                    "the betting deadline has passed.",
                )
                return redirect("tournament:open-biddings")

            if action == "cancel":
                if existing:
                    existing.delete()
                    messages.success(request, "Your bet has been cancelled.")
                else:
                    messages.error(request, "No existing bet was found to cancel.")
                return redirect("tournament:open-biddings")

            if action != "confirm":
                messages.error(request, "Unknown betting action.")
                return redirect("tournament:open-biddings")

            home_score = request.POST.get("home_score", "")
            away_score = request.POST.get("away_score", "")
            if not re.fullmatch(r"[0-9]", home_score) or not re.fullmatch(
                r"[0-9]", away_score
            ):
                messages.error(
                    request,
                    "Enter a complete score using whole numbers from 0 to 9.",
                )
                return redirect("tournament:open-biddings")

            bet = existing or Bet(user=request.user, match_id=match["id"])
            bet.prediction = (int(home_score), int(away_score))
            bet.save()
            messages.success(
                request,
                "Your bet has been updated." if existing else "Your bet has been placed.",
            )
            return redirect("tournament:open-biddings")

    now = timezone.now()
    matches = betting_matches(snapshot.payload, now)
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
        },
    )
