import os
from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError

from accounts.models import User


class Command(BaseCommand):
    help = "Create an active FIFAkumpels administrator account."

    def add_arguments(self, parser):
        parser.add_argument("--email")
        parser.add_argument("--nickname")
        parser.add_argument(
            "--noinput",
            "--no-input",
            action="store_false",
            dest="interactive",
            help="Read credentials from DJANGO_SUPERUSER_* environment variables.",
        )

    def handle(self, *args, **options):
        interactive = options["interactive"]
        email = options["email"] or os.getenv("DJANGO_SUPERUSER_EMAIL")
        nickname = options["nickname"] or os.getenv("DJANGO_SUPERUSER_NICKNAME")

        if interactive:
            email = email or input("Email: ").strip()
            nickname = nickname or input("Nickname: ").strip()
            password = self._read_password()
        else:
            password = os.getenv("DJANGO_SUPERUSER_PASSWORD")

        missing = [
            name
            for name, value in (
                ("email", email),
                ("nickname", nickname),
                ("password", password),
            )
            if not value
        ]
        if missing:
            raise CommandError(
                "Missing required superuser value(s): " + ", ".join(missing)
            )

        try:
            validate_password(password)
            User.objects.create_superuser(
                email=email,
                nickname=nickname,
                password=password,
            )
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        except IntegrityError as exc:
            raise CommandError("An account with this email already exists.") from exc
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(self.style.SUCCESS("FIFAkumpels administrator created."))

    def _read_password(self):
        while True:
            password = getpass("Password: ")
            confirmation = getpass("Password (again): ")
            if password != confirmation:
                self.stderr.write("Passwords do not match.")
                continue
            return password
