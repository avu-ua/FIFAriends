from django.core.management.base import BaseCommand

from tournament.reminders import send_bet_reminders


class Command(BaseCommand):
    help = "Send localized reminders for forthcoming matches without user bets."

    def handle(self, *args, **options):
        result = send_bet_reminders()
        self.stdout.write(
            self.style.SUCCESS(
                "Sent %(emails_sent)s reminder email(s) covering "
                "%(matches_included)s match reminder(s)." % result
            )
        )
