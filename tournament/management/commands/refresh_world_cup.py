from django.core.management.base import BaseCommand, CommandError

from tournament.services import RefreshRateLimitError, refresh_snapshot


class Command(BaseCommand):
    help = "Refresh the cached FIFA World Cup 2026 match and standings data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Refresh even if an attempt was made within the last hour.",
        )

    def handle(self, *args, **options):
        try:
            snapshot = refresh_snapshot(force=options["force"], source="scheduled")
        except RefreshRateLimitError as exc:
            raise CommandError(str(exc)) from exc
        if snapshot.last_error:
            raise CommandError(snapshot.last_error)
        self.stdout.write(
            self.style.SUCCESS(
                f"World Cup data refreshed at {snapshot.fetched_at:%Y-%m-%d %H:%M:%S %Z}."
            )
        )
