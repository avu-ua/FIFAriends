import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _


class ComplexityPasswordValidator:
    def validate(self, password, user=None):
        checks = (
            (r"[A-Z]", _("an uppercase letter")),
            (r"[a-z]", _("a lowercase letter")),
            (r"\d", _("a number")),
            (r"[^A-Za-z0-9]", _("a special character")),
        )
        missing = [label for pattern, label in checks if not re.search(pattern, password)]
        if missing:
            raise ValidationError(
                _("Password must contain %(requirements)s.")
                % {"requirements": ", ".join(missing)},
                code="password_missing_character_type",
            )

    def get_help_text(self):
        return (
            _(
                "Your password must include an uppercase letter, a lowercase letter, "
                "a number, and a special character."
            )
        )
