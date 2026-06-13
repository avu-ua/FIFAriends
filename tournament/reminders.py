from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import ngettext

from accounts.models import User
from accounts.timezones import DEFAULT_TIME_ZONE

from .models import Bet, BetReminder
from .services import (
    betting_deadline,
    betting_is_open,
    build_schedule,
    get_snapshot,
)


REMINDER_WINDOW = timedelta(hours=2)
REMINDER_CLAIM_TIMEOUT = timedelta(minutes=30)
OVERNIGHT_REMINDER_TIME = time(21, 0)
OVERNIGHT_START = time(23, 0)
OVERNIGHT_END = time(11, 0)


def _selected_time_zone(time_zone_name):
    try:
        return ZoneInfo(time_zone_name)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return ZoneInfo(DEFAULT_TIME_ZONE)


def reminder_time(match, time_zone_name=DEFAULT_TIME_ZONE):
    selected_time_zone = _selected_time_zone(time_zone_name)
    kickoff = match["kickoff"].astimezone(selected_time_zone)
    kickoff_time = kickoff.time().replace(tzinfo=None)
    if kickoff_time >= OVERNIGHT_START or kickoff_time <= OVERNIGHT_END:
        reminder_date = kickoff.date()
        if kickoff_time <= OVERNIGHT_END:
            reminder_date -= timedelta(days=1)
        return datetime.combine(
            reminder_date,
            OVERNIGHT_REMINDER_TIME,
            tzinfo=selected_time_zone,
        )
    return kickoff - REMINDER_WINDOW


def due_matches(payload, now=None, time_zone_name=DEFAULT_TIME_ZONE):
    now = now or timezone.now()
    matches = []
    for match in build_schedule(payload):
        try:
            match["id"] = int(match["id"])
        except (TypeError, ValueError):
            continue
        match["deadline"] = betting_deadline(match)
        if (
            not match["is_refunded"]
            and reminder_time(match, time_zone_name) <= now
            and betting_is_open(match, now)
            and now < match["deadline"]
        ):
            matches.append(match)
    return matches


def _claim_matches(user, matches, now):
    claimed = []
    with transaction.atomic():
        for match in matches:
            reminder = (
                BetReminder.objects.select_for_update()
                .filter(user=user, match_id=match["id"])
                .first()
            )
            if reminder and reminder.sent_at:
                continue
            if reminder:
                if reminder.created_at > now - REMINDER_CLAIM_TIMEOUT:
                    continue
                reminder.created_at = now
                reminder.save(update_fields=["created_at"])
            else:
                BetReminder.objects.create(
                    user=user,
                    match_id=match["id"],
                )
            claimed.append(match)
    return claimed


def _release_claims(user, matches):
    BetReminder.objects.filter(
        user=user,
        match_id__in=[match["id"] for match in matches],
        sent_at__isnull=True,
    ).delete()


def _send_user_reminder(user, matches):
    match_count = len(matches)
    base_url = settings.APP_BASE_URL
    context = {
        "nickname": user.nickname,
        "matches": matches,
        "make_bet_url": f"{base_url}{reverse('tournament:open-biddings')}",
        "settings_url": f"{base_url}{reverse('accounts:settings')}",
    }
    with translation.override(user.language), timezone.override(
        _selected_time_zone(user.time_zone)
    ):
        subject = ngettext(
            "FIFAkumpels reminder: place your bet before kickoff",
            "FIFAkumpels reminder: place your bets before kickoff",
            match_count,
        )
        text_body = render_to_string(
            "tournament/email/bet_reminder.txt",
            context,
        )
        html_body = render_to_string(
            "tournament/email/bet_reminder.html",
            context,
        )
    email = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
    )
    email.attach_alternative(html_body, "text/html")
    email.send()


def send_bet_reminders(now=None, snapshot=None):
    now = now or timezone.now()
    snapshot = snapshot or get_snapshot()
    users = User.objects.filter(
        is_active=True,
        bet_reminders_enabled=True,
    ).order_by("pk")
    emails_sent = 0
    matches_included = 0
    matches_by_time_zone = {}

    for user in users:
        selected_time_zone = user.time_zone or DEFAULT_TIME_ZONE
        if selected_time_zone not in matches_by_time_zone:
            matches_by_time_zone[selected_time_zone] = due_matches(
                snapshot.payload,
                now,
                selected_time_zone,
            )
        matches = matches_by_time_zone[selected_time_zone]
        if not matches:
            continue
        match_ids = [match["id"] for match in matches]
        placed_match_ids = set(
            Bet.objects.filter(
                user=user,
                match_id__in=match_ids,
            ).values_list("match_id", flat=True)
        )
        missing_matches = [
            match for match in matches if match["id"] not in placed_match_ids
        ]
        claimed_matches = _claim_matches(user, missing_matches, now)
        if not claimed_matches:
            continue
        user.refresh_from_db(fields=["bet_reminders_enabled"])
        if not user.bet_reminders_enabled:
            _release_claims(user, claimed_matches)
            continue
        newly_placed_match_ids = set(
            Bet.objects.filter(
                user=user,
                match_id__in=[match["id"] for match in claimed_matches],
            ).values_list("match_id", flat=True)
        )
        if newly_placed_match_ids:
            no_longer_missing = [
                match
                for match in claimed_matches
                if match["id"] in newly_placed_match_ids
            ]
            _release_claims(user, no_longer_missing)
            claimed_matches = [
                match
                for match in claimed_matches
                if match["id"] not in newly_placed_match_ids
            ]
        if not claimed_matches:
            continue
        try:
            _send_user_reminder(user, claimed_matches)
        except Exception:
            _release_claims(user, claimed_matches)
            raise
        BetReminder.objects.filter(
            user=user,
            match_id__in=[match["id"] for match in claimed_matches],
            sent_at__isnull=True,
        ).update(sent_at=timezone.now())
        emails_sent += 1
        matches_included += len(claimed_matches)

    return {
        "emails_sent": emails_sent,
        "matches_included": matches_included,
    }
