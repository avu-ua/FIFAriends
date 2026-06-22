from django.utils.translation import gettext as _

from .models import Bet
from .services import calculate_settlements, get_snapshot


def build_played_bids_data(current_user=None, snapshot=None):
    snapshot = snapshot or get_snapshot()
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
            (
                cell
                for cell in cells
                if current_user is not None and cell["user"].pk == current_user.pk
            ),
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

    summaries = sorted(
        summary_by_user.values(),
        key=lambda summary: (
            -summary["points_balance"],
            summary["user"].nickname.casefold(),
        ),
    )
    summary_lines = [
        {
            "label": _("Number of bets"),
            "values": [summary["number_of_bets"] for summary in summaries],
        },
        {
            "label": _("Number of wins"),
            "values": [summary["number_of_wins"] for summary in summaries],
        },
        {
            "label": _("Number of second-prize wins"),
            "values": [
                summary["number_of_second_prize_wins"] for summary in summaries
            ],
        },
        {
            "label": _("Points balance"),
            "values": [summary["points_balance"] for summary in summaries],
            "is_balance": True,
        },
    ]

    running_balances = {user.pk: 0 for user in users}
    chart_matches = []
    chart_values = {user.pk: [] for user in users}
    for settlement in reversed(detailed_rows):
        chart_matches.append(
            {
                "id": settlement["match"]["id"],
                "home": {
                    "crest": settlement["match"]["home"]["crest"],
                    "score": settlement["match"]["home_score"],
                },
                "away": {
                    "crest": settlement["match"]["away"]["crest"],
                    "score": settlement["match"]["away_score"],
                },
            }
        )
        for cell in settlement["cells"]:
            running_balances[cell["user"].pk] += cell["balance"]
        for user in users:
            chart_values[user.pk].append(running_balances[user.pk])

    chart_data = {
        "matches": chart_matches,
        "series": [
            {
                "name": summary["user"].nickname,
                "values": chart_values[summary["user"].pk],
            }
            for summary in summaries
        ],
    }

    return {
        "users": users,
        "summaries": summaries,
        "summary_lines": summary_lines,
        "settlements": detailed_rows,
        "chart_data": chart_data,
        "snapshot": snapshot,
        "preferred_table_width": 320 + len(users) * 105,
    }
