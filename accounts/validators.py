import re

from django.core.exceptions import ValidationError


class ComplexityPasswordValidator:
    def validate(self, password, user=None):
        checks = (
            (r"[A-Z]", "an uppercase letter"),
            (r"[a-z]", "a lowercase letter"),
            (r"\d", "a number"),
            (r"[^A-Za-z0-9]", "a special character"),
        )
        missing = [label for pattern, label in checks if not re.search(pattern, password)]
        if missing:
            raise ValidationError(
                "Password must contain " + ", ".join(missing) + ".",
                code="password_missing_character_type",
            )

    def get_help_text(self):
        return (
            "Your password must include an uppercase letter, a lowercase letter, "
            "a number, and a special character."
        )
