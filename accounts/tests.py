import re
from datetime import timedelta
from io import BytesIO

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from tournament.models import Bet, CompetitionSnapshot
from .models import RegistrationCode, User
from .services import issue_registration_code


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    FIELD_ENCRYPTION_KEY="L0d6_PkNlxxXRI2vS0FgfJKNRxQ4jKJss5cwaffVl_Q=",
    BLIND_INDEX_KEY="test-only-blind-index-key",
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    },
)
class AccountFlowTests(TestCase):
    strong_password = "WorldCup!2026"

    def accept_terms(self):
        response = self.client.post(
            reverse("accounts:terms"),
            {"decision": "agree"},
        )
        self.assertRedirects(response, reverse("accounts:signup"))

    def create_admin(self):
        return User.objects.create_user(
            "owner@example.com",
            "Captain",
            self.strong_password,
            is_active=True,
            is_admin=True,
            is_staff=True,
        )

    def test_home_uses_ball_following_tips_instead_of_construction_card(self):
        user = User.objects.create_user(
            "player@example.com",
            "Player",
            self.strong_password,
            is_active=True,
        )
        self.client.force_login(user, backend="accounts.backends.EmailBackend")

        response = self.client.get(reverse("home"))

        self.assertContains(response, 'data-ball-tip')
        self.assertContains(response, "Tip 1 / 6")
        self.assertContains(
            response,
            "Click on User Profile icon to select a language",
        )
        self.assertContains(response, "js/home-tips.js")
        self.assertNotContains(response, "Under construction")
        self.assertNotContains(response, "hero-card")

    def test_initial_admin_registration_and_resend(self):
        self.accept_terms()
        response = self.client.post(
            reverse("accounts:signup"),
            {
                "nickname": "FirstAdmin",
                "email": "first@example.com",
                "password1": self.strong_password,
                "password2": self.strong_password,
                "account_type": "admin",
            },
        )
        self.assertRedirects(response, reverse("accounts:verify-admin"))
        user = User.objects.get()
        self.assertFalse(user.is_active)
        old_digest = user.registration_code.digest
        self.assertEqual(mail.outbox[0].to, ["fifariend@gmail.com"])

        self.client.post(reverse("accounts:resend-admin-code"))
        new_record = RegistrationCode.objects.get(user=user)
        self.assertNotEqual(old_digest, new_record.digest)
        code = re.search(r"\b\d{6}\b", mail.outbox[-1].body).group()

        response = self.client.post(reverse("accounts:verify-admin"), {"code": code})
        self.assertRedirects(response, reverse("home"))
        user.refresh_from_db()
        self.assertTrue(user.is_admin)
        self.assertTrue(user.is_active)

    def test_standard_registration_is_approved_without_identity_disclosure(self):
        admin = self.create_admin()
        self.accept_terms()
        response = self.client.post(
            reverse("accounts:signup"),
            {
                "nickname": "Striker",
                "email": "striker@example.com",
                "password1": self.strong_password,
                "password2": self.strong_password,
            },
        )
        self.assertRedirects(response, reverse("accounts:signup-pending"))
        applicant = User.objects.get(email_hash__isnull=False, is_admin=False)
        code = re.search(r"\b\d{6}\b", mail.outbox[-1].body).group()
        self.assertFalse(applicant.is_active)

        self.client.force_login(admin, backend="accounts.backends.EmailBackend")
        response = self.client.post(
            reverse("accounts:approve-user"),
            {"code": code},
            follow=True,
        )
        self.assertRedirects(response, reverse("accounts:approve-user"))
        applicant.refresh_from_db()
        self.assertTrue(applicant.is_active)

        self.assertContains(response, "A new user has been allowed")
        self.assertNotContains(response, "Striker")
        self.assertNotContains(response, "striker@example.com")

    def test_identity_and_codes_are_not_stored_as_plaintext(self):
        user = User.objects.create_user(
            "private@example.com",
            "SecretName",
            self.strong_password,
        )
        issue_registration_code(user, RegistrationCode.Purpose.STANDARD)
        code = re.search(r"\b\d{6}\b", mail.outbox[-1].body).group()
        user.refresh_from_db()
        record = user.registration_code

        self.assertNotIn("private@example.com", user.encrypted_email)
        self.assertNotIn("SecretName", user.encrypted_nickname)
        self.assertNotEqual(code, record.digest)
        self.assertNotIn(self.strong_password, user.password)
        self.assertEqual(user.email, "private@example.com")
        self.assertEqual(user.nickname, "SecretName")

    def test_expired_approval_code_is_rejected(self):
        admin = self.create_admin()
        applicant = User.objects.create_user(
            "late@example.com",
            "Late",
            self.strong_password,
        )
        issue_registration_code(applicant, RegistrationCode.Purpose.STANDARD)
        code = re.search(r"\b\d{6}\b", mail.outbox[-1].body).group()
        RegistrationCode.objects.filter(user=applicant).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.client.force_login(admin, backend="accounts.backends.EmailBackend")
        response = self.client.post(
            reverse("accounts:approve-user"),
            {"code": code},
            follow=True,
        )
        self.assertContains(response, "Incorrect code has been entered")
        applicant.refresh_from_db()
        self.assertFalse(applicant.is_active)

    def test_admin_panel_is_restricted_and_links_to_user_approval(self):
        admin = self.create_admin()
        self.client.force_login(admin, backend="accounts.backends.EmailBackend")
        response = self.client.get(reverse("accounts:admin-panel"))
        self.assertContains(response, "Approve user")
        self.assertContains(response, reverse("accounts:approve-user"))
        self.assertContains(response, "Export Summary table")
        self.assertContains(response, "Export Detailed table")
        self.assertContains(response, reverse("accounts:export-outcomes-summary"))
        self.assertContains(response, reverse("accounts:export-outcomes-detailed"))
        self.assertContains(
            response,
            f'href="{reverse("accounts:admin-panel")}"',
        )
        self.assertContains(response, "images/profile.png")
        self.assertContains(response, "mobile-menu")

        standard_user = User.objects.create_user(
            "player@example.com",
            "Player",
            self.strong_password,
            is_active=True,
        )
        self.client.force_login(
            standard_user,
            backend="accounts.backends.EmailBackend",
        )
        response = self.client.get(reverse("accounts:admin-panel"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            f"{reverse('accounts:login')}?next={reverse('accounts:admin-panel')}",
        )

    def _create_settled_export_data(self, admin):
        friend = User.objects.create_user(
            "export@example.com",
            "Export Friend",
            self.strong_password,
            is_active=True,
        )
        CompetitionSnapshot.objects.create(
            key="world-cup-2026",
            payload={
                "matches": [
                    {
                        "id": 7001,
                        "utcDate": "2026-05-20T18:00:00Z",
                        "status": "FINISHED",
                        "stage": "GROUP_STAGE",
                        "group": "GROUP_A",
                        "homeTeam": {
                            "id": 10,
                            "name": "Mexico",
                            "shortName": "Mexico",
                            "tla": "MEX",
                        },
                        "awayTeam": {
                            "id": 20,
                            "name": "USA",
                            "shortName": "USA",
                            "tla": "USA",
                        },
                        "score": {
                            "winner": "HOME_TEAM",
                            "fullTime": {"home": 2, "away": 1},
                        },
                    }
                ]
            },
            fetched_at=timezone.now(),
        )
        for user, prediction in ((admin, (2, 1)), (friend, (0, 0))):
            bet = Bet(user=user, match_id=7001)
            bet.prediction = prediction
            bet.save()

    def test_admin_can_export_styled_summary_and_detailed_workbooks(self):
        admin = self.create_admin()
        self._create_settled_export_data(admin)
        self.client.force_login(admin, backend="accounts.backends.EmailBackend")

        summary_response = self.client.get(
            reverse("accounts:export-outcomes-summary")
        )
        self.assertEqual(summary_response.status_code, 200)
        self.assertIn(
            "fifariends-summary.xlsx",
            summary_response["Content-Disposition"],
        )
        summary = load_workbook(BytesIO(summary_response.content))
        summary_sheet = summary["FIFAriends Summary"]
        self.assertEqual(summary_sheet["A1"].value, "FIFAriends Summary")
        self.assertEqual(summary_sheet["A4"].value, "Description")
        self.assertEqual(summary_sheet["A8"].value, "Points balance")
        self.assertTrue(summary_sheet["A8"].font.bold)
        self.assertEqual(
            sum(cell.value for cell in summary_sheet[8][1:]),
            0,
        )

        detailed_response = self.client.get(
            reverse("accounts:export-outcomes-detailed")
        )
        self.assertEqual(detailed_response.status_code, 200)
        self.assertIn(
            "fifariends-detailed.xlsx",
            detailed_response["Content-Disposition"],
        )
        detailed = load_workbook(BytesIO(detailed_response.content))
        detailed_sheet = detailed["FIFAriends Detailed"]
        self.assertEqual(detailed_sheet["A4"].value, "Matches")
        self.assertIn("MEX 2 : 1 USA", detailed_sheet["A5"].value)
        self.assertTrue(detailed_sheet["A5"].font.bold)
        self.assertEqual(detailed_sheet["A6"].value, "Bet")
        self.assertFalse(detailed_sheet["B6"].font.bold)
        self.assertTrue(detailed_sheet.row_dimensions[6].hidden)
        self.assertEqual(detailed_sheet.row_dimensions[6].outlineLevel, 1)

    def test_standard_user_cannot_export_outcomes(self):
        standard_user = User.objects.create_user(
            "standard-export@example.com",
            "Standard",
            self.strong_password,
            is_active=True,
        )
        self.client.force_login(
            standard_user,
            backend="accounts.backends.EmailBackend",
        )
        for route in (
            "accounts:export-outcomes-summary",
            "accounts:export-outcomes-detailed",
        ):
            response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("accounts:login"), response.url)

    def test_login_recovery_and_password_change(self):
        user = User.objects.create_user(
            "player@example.com",
            "Player",
            self.strong_password,
            is_active=True,
        )
        response = self.client.post(
            reverse("accounts:login"),
            {"email": "PLAYER@example.com", "password": self.strong_password},
        )
        self.assertRedirects(response, reverse("home"))

        response = self.client.post(
            reverse("accounts:change-password"),
            {
                "email": "player@example.com",
                "current_password": self.strong_password,
                "new_password1": "NewWorldCup!27",
                "new_password2": "NewWorldCup!27",
            },
        )
        self.assertRedirects(response, reverse("accounts:settings"))
        user.refresh_from_db()
        self.assertTrue(user.check_password("NewWorldCup!27"))

        self.client.post(reverse("accounts:logout"))
        response = self.client.post(
            reverse("accounts:forgot-password"),
            {"email": "player@example.com"},
        )
        self.assertContains(response, "If your email address is registered")
        self.assertEqual(len(mail.outbox), 1)
        user.refresh_from_db()
        self.assertFalse(user.check_password("NewWorldCup!27"))

    def test_login_rejects_external_next_url(self):
        User.objects.create_user(
            "player@example.com",
            "Player",
            self.strong_password,
            is_active=True,
        )
        response = self.client.post(
            f"{reverse('accounts:login')}?next=https://example.org/phishing",
            {"email": "player@example.com", "password": self.strong_password},
        )
        self.assertRedirects(response, reverse("home"))

    def test_password_complexity_is_enforced(self):
        self.accept_terms()
        response = self.client.post(
            reverse("accounts:signup"),
            {
                "nickname": "Weak",
                "email": "weak@example.com",
                "password1": "alllowercase",
                "password2": "alllowercase",
                "account_type": "standard",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "uppercase letter")
        self.assertFalse(User.objects.exists())

    def test_signup_requires_terms_acceptance(self):
        response = self.client.get(reverse("accounts:signup"))
        self.assertRedirects(response, reverse("accounts:terms"))

        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, reverse("accounts:terms"))
        self.assertNotContains(
            response,
            f'href="{reverse("accounts:signup")}"',
        )

    def test_terms_cancel_and_acceptance(self):
        response = self.client.get(reverse("accounts:terms"))
        self.assertContains(response, "Welcome to FIFAriends")
        self.assertContains(response, "Agree &amp; continue", html=True)

        response = self.client.post(
            reverse("accounts:terms"),
            {"decision": "cancel"},
        )
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("terms_accepted", self.client.session)

        self.accept_terms()
        response = self.client.get(reverse("accounts:signup"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Create your account")
