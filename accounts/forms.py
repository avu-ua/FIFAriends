from django import forms
from django.contrib.auth import authenticate, password_validation
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils.translation import gettext_lazy as _

from .crypto import blind_index
from .models import User


class StyledFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class SignupForm(StyledFormMixin, forms.Form):
    nickname = forms.CharField(max_length=40, label=_("Nickname"))
    email = forms.EmailField(label=_("Email"))
    password1 = forms.CharField(label=_("Password"), widget=forms.PasswordInput)
    password2 = forms.CharField(label=_("Confirm password"), widget=forms.PasswordInput)
    account_type = forms.ChoiceField(
        choices=(("standard", _("Standard user")), ("admin", _("Administrator"))),
        widget=forms.RadioSelect,
        required=False,
    )

    def __init__(self, *args, allow_admin=False, **kwargs):
        self.allow_admin = allow_admin
        super().__init__(*args, **kwargs)
        if not allow_admin:
            self.fields.pop("account_type")

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data["email"]).strip()
        validate_email(email)
        if User.objects.filter(email_hash=blind_index(email)).exists():
            raise ValidationError(_("An account with this email address already exists."))
        return email

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if password1 and password1 != password2:
            self.add_error("password2", _("The passwords do not match."))
        if password1:
            try:
                password_validation.validate_password(password1)
            except ValidationError as exc:
                self.add_error("password1", exc)
        if not self.allow_admin:
            cleaned["account_type"] = "standard"
        return cleaned


class CodeForm(StyledFormMixin, forms.Form):
    code = forms.RegexField(
        regex=r"^\d{6}$",
        max_length=6,
        min_length=6,
        label=_("Six-digit code"),
        error_messages={"invalid": _("Enter a six-digit code.")},
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code"}),
    )


class LoginForm(StyledFormMixin, forms.Form):
    email = forms.EmailField(label=_("Email"))
    password = forms.CharField(label=_("Password"), widget=forms.PasswordInput)

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("email") and cleaned.get("password"):
            self.user_cache = authenticate(
                self.request,
                email=cleaned["email"],
                password=cleaned["password"],
            )
            if self.user_cache is None:
                raise ValidationError(_("Invalid email address or password."))
        return cleaned

    def get_user(self):
        return self.user_cache


class EmailForm(StyledFormMixin, forms.Form):
    email = forms.EmailField(label=_("Email"))


class PasswordChangeForm(StyledFormMixin, forms.Form):
    email = forms.EmailField(label=_("Email"))
    current_password = forms.CharField(
        label=_("Current password"),
        widget=forms.PasswordInput,
    )
    new_password1 = forms.CharField(label=_("New password"), widget=forms.PasswordInput)
    new_password2 = forms.CharField(label=_("Confirm new password"), widget=forms.PasswordInput)

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = self.cleaned_data["email"]
        if blind_index(email) != self.user.email_hash:
            raise ValidationError(_("The email address does not match your account."))
        return email

    def clean_current_password(self):
        password = self.cleaned_data["current_password"]
        if not self.user.check_password(password):
            raise ValidationError(_("Your current password is incorrect."))
        return password

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("new_password1")
        if password1 and password1 != cleaned.get("new_password2"):
            self.add_error("new_password2", _("The passwords do not match."))
        if password1:
            try:
                password_validation.validate_password(password1, self.user)
            except ValidationError as exc:
                self.add_error("new_password1", exc)
        return cleaned
