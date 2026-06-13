import secrets
import string

from django.conf import settings
from django.core.mail import send_mail

from .models import RegistrationCode


def numeric_code():
    return f"{secrets.randbelow(1_000_000):06d}"


def issue_registration_code(user, purpose):
    code = numeric_code()
    RegistrationCode.issue(user, code, purpose)
    if purpose == RegistrationCode.Purpose.ADMIN:
        send_mail(
            "FIFAkumpels administrator verification code",
            f"Your FIFAkumpels administrator verification code is {code}. "
            "It expires in 15 minutes.",
            settings.DEFAULT_FROM_EMAIL,
            [settings.SERVICE_EMAIL],
        )
    else:
        send_mail(
            "Complete your FIFAkumpels registration",
            f"Your six-digit verification code is {code}.\n\n"
            "Within 48 hours, contact the FIFAkumpels administrator in person and "
            "give them this code. Give the administrator only this code, never "
            "your password. Once the administrator confirms approval, visit the "
            "login page and sign in with your email address and password.",
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
        )


def generated_password(length=16):
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(length))
        if (
            any(c.islower() for c in password)
            and any(c.isupper() for c in password)
            and any(c.isdigit() for c in password)
            and any(c in "!@#$%^&*" for c in password)
        ):
            return password
