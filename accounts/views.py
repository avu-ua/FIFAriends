from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.mail import send_mail
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.decorators.http import require_http_methods, require_POST

from tournament.exports import detailed_workbook, summary_workbook, workbook_bytes
from tournament.services import (
    RefreshInProgressError,
    RefreshRateLimitError,
    get_snapshot,
    refresh_limit_status,
    refresh_snapshot,
)

from .crypto import blind_index
from .forms import CodeForm, EmailForm, LoginForm, PasswordChangeForm, SignupForm
from .models import RegistrationCode, User
from .services import generated_password, issue_registration_code
from .timezones import time_zone_choices


@require_http_methods(["GET", "POST"])
def terms(request):
    if request.method == "POST":
        if request.POST.get("decision") == "agree":
            request.session["terms_accepted"] = True
            return redirect("accounts:signup")
        return redirect("accounts:login")

    requested_language = request.GET.get("lang")
    if requested_language in User.Language.values:
        request.session["terms_language"] = requested_language
    language = request.session.get("terms_language", User.Language.ENGLISH)
    if language not in User.Language.values:
        language = User.Language.ENGLISH

    with translation.override(language):
        return render(
            request,
            "accounts/terms.html",
            {"terms_language": language},
        )


def signup(request):
    if not request.session.get("terms_accepted"):
        return redirect("accounts:terms")

    allow_admin = not User.objects.filter(is_admin=True).exists()
    form = SignupForm(request.POST or None, allow_admin=allow_admin)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            wants_admin = form.cleaned_data["account_type"] == "admin" and allow_admin
            if wants_admin and User.objects.select_for_update().filter(is_admin=True).exists():
                form.add_error(None, _("An administrator has already been registered."))
            else:
                user = User.objects.create_user(
                    email=form.cleaned_data["email"],
                    nickname=form.cleaned_data["nickname"],
                    password=form.cleaned_data["password1"],
                    is_active=False,
                )
                purpose = (
                    RegistrationCode.Purpose.ADMIN
                    if wants_admin
                    else RegistrationCode.Purpose.STANDARD
                )
                issue_registration_code(user, purpose)
                request.session["pending_registration_id"] = user.pk
                request.session.pop("terms_accepted", None)
                return redirect(
                    "accounts:verify-admin"
                    if wants_admin
                    else "accounts:signup-pending"
                )
    return render(request, "accounts/signup.html", {"form": form, "allow_admin": allow_admin})


def signup_pending(request):
    return render(request, "accounts/signup_pending.html")


def verify_admin(request):
    user_id = request.session.get("pending_registration_id")
    user = get_object_or_404(User, pk=user_id, is_active=False)
    code_record = get_object_or_404(
        RegistrationCode,
        user=user,
        purpose=RegistrationCode.Purpose.ADMIN,
    )
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            if User.objects.select_for_update().filter(is_admin=True).exclude(pk=user.pk).exists():
                messages.error(request, _("An administrator has already been registered."))
                return redirect("accounts:signup")
            if code_record.is_valid(form.cleaned_data["code"]):
                code_record.consume()
                user.is_active = True
                user.is_admin = True
                user.is_staff = True
                user.save(update_fields=["is_active", "is_admin", "is_staff"])
                request.session.pop("pending_registration_id", None)
                login(request, user, backend="accounts.backends.EmailBackend")
                messages.success(request, _("Administrator account created."))
                return redirect("home")
            form.add_error("code", _("The code is incorrect or has expired."))
    return render(request, "accounts/verify_admin.html", {"form": form})


@require_POST
def resend_admin_code(request):
    user_id = request.session.get("pending_registration_id")
    user = get_object_or_404(User, pk=user_id, is_active=False)
    issue_registration_code(user, RegistrationCode.Purpose.ADMIN)
    messages.success(
        request,
        _("A fresh code has been sent. The previous code is no longer valid."),
    )
    return redirect("accounts:verify-admin")


def login_view(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = LoginForm(request, request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.get_user(), backend="accounts.backends.EmailBackend")
        next_url = request.GET.get("next")
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect("home")
    return render(request, "accounts/login.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("accounts:login")


@login_required
@require_POST
def set_language(request):
    language = request.POST.get("language")
    if language in User.Language.values:
        request.user.language = language
        request.user.save(update_fields=["language"])
    next_url = request.POST.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect("home")


def forgot_password(request):
    form = EmailForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = User.objects.filter(
            email_hash=blind_index(form.cleaned_data["email"]),
            is_active=True,
        ).first()
        if user:
            password = generated_password()
            user.set_password(password)
            user.save(update_fields=["password"])
            send_mail(
                "Your new FIFAkumpels password",
                f"Your temporary FIFAkumpels password is:\n\n{password}\n\n"
                "Sign in and change it from Settings as soon as possible.",
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
            )
        return render(request, "accounts/forgot_password_done.html")
    return render(request, "accounts/forgot_password.html", {"form": form})


def _is_admin(user):
    return user.is_authenticated and user.is_admin


@user_passes_test(_is_admin)
def admin_panel(request):
    return render(
        request,
        "accounts/admin_panel.html",
        {
            "snapshot": get_snapshot(),
            "refresh_status": refresh_limit_status(),
        },
    )


@user_passes_test(_is_admin)
@require_POST
def update_data(request):
    try:
        snapshot = refresh_snapshot(force=True, source="admin")
    except RefreshRateLimitError:
        messages.error(
            request,
            _("The maximum of 10 data updates within one hour has been reached."),
        )
    except RefreshInProgressError:
        messages.error(request, _("A data update is already in progress."))
    else:
        if snapshot.last_error:
            messages.error(
                request,
                _("The data update failed: %(error)s")
                % {"error": snapshot.last_error},
            )
        else:
            messages.success(
                request,
                _(
                    "Tournament data has been updated. Related tables and bid "
                    "calculations now use the latest available results."
                ),
            )
    return redirect("accounts:admin-panel")


def _excel_response(workbook, filename):
    response = HttpResponse(
        workbook_bytes(workbook),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@user_passes_test(_is_admin)
def export_outcomes_summary(request):
    return _excel_response(summary_workbook(), "fifakumpels-summary.xlsx")


@user_passes_test(_is_admin)
def export_outcomes_detailed(request):
    return _excel_response(
        detailed_workbook(request.user.time_zone),
        "fifakumpels-detailed.xlsx",
    )


@user_passes_test(_is_admin)
def approve_user(request):
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        candidates = RegistrationCode.objects.filter(
            purpose=RegistrationCode.Purpose.STANDARD,
            used_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        matched = next(
            (record for record in candidates if record.is_valid(form.cleaned_data["code"])),
            None,
        )
        if matched:
            with transaction.atomic():
                matched.consume()
                matched.user.is_active = True
                matched.user.save(update_fields=["is_active"])
            messages.success(request, _("A new user has been allowed to use the app."))
            return redirect("accounts:approve-user")
        messages.error(
            request,
            _("Incorrect code has been entered. No new user has been admitted."),
        )
    return render(request, "accounts/approve_user.html", {"form": form})


@login_required
def settings_view(request):
    return render(
        request,
        "accounts/settings.html",
        {"time_zones": time_zone_choices()},
    )


@login_required
@require_POST
def update_time_zone(request):
    selected_time_zone = request.POST.get("time_zone", "")
    if selected_time_zone not in time_zone_choices():
        messages.error(request, _("Select a valid time zone."))
        return redirect("accounts:settings")

    request.user.time_zone = selected_time_zone
    request.user.save(update_fields=["time_zone"])
    messages.success(request, _("Your time zone has been updated."))
    return redirect("accounts:settings")


@login_required
@require_POST
def update_bet_reminders(request):
    request.user.bet_reminders_enabled = request.POST.get("enabled") == "true"
    request.user.save(update_fields=["bet_reminders_enabled"])
    messages.success(request, _("Your email reminder preference has been updated."))
    return redirect("accounts:settings")


@login_required
def change_password(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        request.user.set_password(form.cleaned_data["new_password1"])
        request.user.save(update_fields=["password"])
        update_session_auth_hash(request, request.user)
        messages.success(request, _("Your password has been changed."))
        return redirect("accounts:settings")
    return render(request, "accounts/change_password.html", {"form": form})


@login_required
def home(request):
    return render(request, "home.html")
