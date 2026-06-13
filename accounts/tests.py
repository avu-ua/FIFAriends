import json
import re
from datetime import timedelta
from io import BytesIO, StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from tournament.models import Bet, CompetitionRefreshAttempt, CompetitionSnapshot
from .models import RegistrationCode, User
from .services import issue_registration_code


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="fifakumpels@gmail.com",
    SERVICE_EMAIL="fifakumpels@gmail.com",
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

    def test_create_superuser_sets_all_administrator_flags(self):
        user = User.objects.create_superuser(
            "superuser@example.com",
            "Superuser",
            self.strong_password,
        )

        self.assertTrue(user.is_active)
        self.assertTrue(user.is_admin)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

    def test_createsuperuser_command_uses_plain_email_and_nickname(self):
        output = StringIO()
        environment = {
            "DJANGO_SUPERUSER_EMAIL": "command@example.com",
            "DJANGO_SUPERUSER_NICKNAME": "CommandAdmin",
            "DJANGO_SUPERUSER_PASSWORD": self.strong_password,
        }

        with patch.dict("os.environ", environment):
            call_command("createsuperuser", interactive=False, stdout=output)

        user = User.objects.get_by_natural_key("command@example.com")
        self.assertEqual(user.nickname, "CommandAdmin")
        self.assertTrue(user.is_admin)
        self.assertIn("FIFAkumpels administrator created.", output.getvalue())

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
        self.assertContains(response, "FIFA<span>kumpels</span>")
        self.assertContains(response, "Tip 1 / 8")
        self.assertContains(
            response,
            "Times are shown in Zurich time (CET/CEST) by default.",
        )
        self.assertContains(
            response,
            "Click on User Profile icon to select a language",
        )
        self.assertContains(
            response,
            r"Menu item \u0022Info \u002D\u003E Rankings\u0022 may help you "
            "with your decision as to what team to place your bet on.",
        )
        self.assertContains(response, r"Info \u002D\u003E Standings")
        self.assertContains(response, r"Info \u002D\u003E Schedules")
        self.assertContains(response, "js/home-tips.js")
        self.assertNotContains(response, "Under construction")
        self.assertNotContains(response, "hero-card")

    def test_language_selection_is_persisted_and_applied(self):
        user = User.objects.create_user(
            "language@example.com",
            "UntranslatedNickname",
            self.strong_password,
            is_active=True,
        )
        self.client.force_login(user, backend="accounts.backends.EmailBackend")

        response = self.client.post(
            reverse("accounts:set-language"),
            {"language": "uk", "next": reverse("home")},
            follow=True,
        )

        user.refresh_from_db()
        self.assertEqual(user.language, "uk")
        self.assertContains(response, "Правила ставок")
        self.assertContains(response, "Турнірні таблиці")
        self.assertContains(response, "UntranslatedNickname")
        self.assertContains(response, "FIFAkumpels")
        self.assertContains(response, 'lang="uk"')

        response = self.client.post(
            reverse("accounts:set-language"),
            {"language": "ru", "next": reverse("tournament:rules")},
            follow=True,
        )
        user.refresh_from_db()
        self.assertEqual(user.language, "ru")
        self.assertContains(response, "Обязан ли я делать ставки?")
        self.assertContains(response, "FIFA World Cup 2026")

    def test_language_menu_lists_en_ua_ru_in_order(self):
        user = User.objects.create_user(
            "order@example.com",
            "Player",
            self.strong_password,
            is_active=True,
        )
        self.client.force_login(user, backend="accounts.backends.EmailBackend")

        content = self.client.get(reverse("home")).content.decode()

        self.assertLess(content.index(">EN</button>"), content.index(">UA</button>"))
        self.assertLess(content.index(">UA</button>"), content.index(">RU</button>"))
        self.assertIn('images/translate.png', content)

    def test_requested_russian_wording_is_rendered(self):
        user = User.objects.create_user(
            "russian@example.com",
            "Player",
            self.strong_password,
            is_active=True,
            language="ru",
        )
        self.client.force_login(user, backend="accounts.backends.EmailBackend")

        response = self.client.get(reverse("tournament:rules"))
        self.assertContains(
            response,
            "Окончательным результатом для целей ставок считается результат "
            "после дополнительного времени и серии пенальти",
        )
        self.assertContains(
            response,
            "Нужно ли мне рассчитываться наличными после каждого матча?",
        )

        response = self.client.get(reverse("tournament:index"))
        self.assertContains(response, "Плей-офф")
        self.assertContains(response, "Матчи от 1/16 финала до финала")

        response = self.client.get(reverse("accounts:settings"))
        self.assertContains(response, "Смена пароля")
        self.assertContains(response, ">Обновить</a>", html=False)

    def test_requested_ukrainian_wording_and_tips_are_rendered(self):
        user = User.objects.create_user(
            "ukrainian@example.com",
            "Player",
            self.strong_password,
            is_active=True,
            language="uk",
        )
        self.client.force_login(user, backend="accounts.backends.EmailBackend")

        response = self.client.get(reverse("home"))
        content = response.content.decode()
        tips_payload = re.search(
            r'<script type="application/json" data-home-tips>(.*?)</script>',
            content,
            re.DOTALL,
        ).group(1)
        visible_tips = "\n".join(json.loads(tips_payload))
        self.assertNotIn("\\", visible_tips)
        self.assertIn("«Інфо -> Турнірні таблиці»", visible_tips)
        self.assertIn("«Результати ставок» показує", visible_tips)

        response = self.client.get(reverse("tournament:rules"))
        self.assertContains(response, "100 балів")
        self.assertContains(response, "точний рахунок гри")
        self.assertContains(
            response,
            "зробити або змінити ставку не пізніше ніж за 30 хвилин",
        )

        response = self.client.get(reverse("tournament:index"))
        self.assertContains(response, "Плей-офф")
        self.assertContains(response, "Матчі від 1/16 фіналу до фіналу")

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
        self.assertEqual(mail.outbox[0].to, ["fifakumpels@gmail.com"])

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
        self.assertContains(response, "Update data")
        self.assertContains(response, reverse("accounts:update-data"))
        self.assertContains(response, "No successful update has been completed yet.")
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

    @patch("accounts.views.refresh_snapshot")
    def test_admin_can_force_data_update(self, refresh_snapshot):
        admin = self.create_admin()
        self.client.force_login(admin, backend="accounts.backends.EmailBackend")
        fetched_at = timezone.now()
        refresh_snapshot.return_value = SimpleNamespace(
            fetched_at=fetched_at,
            last_error="",
        )

        response = self.client.post(
            reverse("accounts:update-data"),
            follow=True,
        )

        refresh_snapshot.assert_called_once_with(force=True, source="admin")
        self.assertContains(response, "Tournament data has been updated.")

    def test_admin_update_card_is_disabled_at_hourly_limit(self):
        admin = self.create_admin()
        self.client.force_login(admin, backend="accounts.backends.EmailBackend")
        CompetitionRefreshAttempt.objects.bulk_create(
            [CompetitionRefreshAttempt(source="admin") for _ in range(10)]
        )

        response = self.client.get(reverse("accounts:admin-panel"))

        self.assertContains(response, "Updates during the last hour: 10 / 10.")
        self.assertContains(response, "Update limit reached.")
        self.assertContains(response, "disabled")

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
            "fifakumpels-summary.xlsx",
            summary_response["Content-Disposition"],
        )
        summary = load_workbook(BytesIO(summary_response.content))
        summary_sheet = summary["FIFAkumpels Summary"]
        self.assertEqual(summary_sheet["A1"].value, "FIFAkumpels Summary")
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
            "fifakumpels-detailed.xlsx",
            detailed_response["Content-Disposition"],
        )
        detailed = load_workbook(BytesIO(detailed_response.content))
        detailed_sheet = detailed["FIFAkumpels Detailed"]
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

    def test_email_reminders_default_on_and_can_be_disabled_and_enabled(self):
        user = User.objects.create_user(
            "reminders@example.com",
            "Reminders",
            self.strong_password,
            is_active=True,
        )
        self.client.force_login(user, backend="accounts.backends.EmailBackend")

        response = self.client.get(reverse("accounts:settings"))
        self.assertContains(response, "Email reminders")
        self.assertContains(response, "<strong>enabled</strong>.")
        self.assertContains(response, 'name="enabled" value="false"')
        self.assertContains(response, "Disable")
        self.assertNotContains(response, 'type="checkbox"')

        response = self.client.post(
            reverse("accounts:update-bet-reminders"),
            {"enabled": "false"},
            follow=True,
        )
        user.refresh_from_db()
        self.assertFalse(user.bet_reminders_enabled)
        self.assertContains(
            response,
            "Your email reminder preference has been updated.",
        )
        self.assertContains(response, "<strong>disabled</strong>.")
        self.assertContains(response, 'name="enabled" value="true"')
        self.assertContains(response, "Enable")

        self.client.post(
            reverse("accounts:update-bet-reminders"),
            {"enabled": "true"},
        )
        user.refresh_from_db()
        self.assertTrue(user.bet_reminders_enabled)

    def test_time_zone_defaults_to_zurich_and_can_be_updated(self):
        user = User.objects.create_user(
            "timezone@example.com",
            "Time Zone",
            self.strong_password,
            is_active=True,
        )
        self.assertEqual(user.time_zone, "Europe/Zurich")
        self.client.force_login(user, backend="accounts.backends.EmailBackend")

        response = self.client.get(reverse("accounts:settings"))
        self.assertContains(response, 'value="Europe/Zurich" selected')
        self.assertContains(response, 'value="America/New_York"')

        response = self.client.post(
            reverse("accounts:update-time-zone"),
            {"time_zone": "America/New_York"},
            follow=True,
        )
        user.refresh_from_db()
        self.assertEqual(user.time_zone, "America/New_York")
        self.assertContains(response, "Your time zone has been updated.")

        response = self.client.post(
            reverse("accounts:update-time-zone"),
            {"time_zone": "Not/A_Time_Zone"},
            follow=True,
        )
        user.refresh_from_db()
        self.assertEqual(user.time_zone, "America/New_York")
        self.assertContains(response, "Select a valid time zone.")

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
        self.assertContains(response, "Welcome to FIFAkumpels")
        self.assertContains(response, "Agree &amp; continue", html=True)
        self.assertContains(response, "?lang=en")
        self.assertContains(response, "?lang=uk")
        self.assertContains(response, "?lang=ru")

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

    def test_terms_language_switches_do_not_translate_signup(self):
        response = self.client.get(
            reverse("accounts:terms"),
            {"lang": "uk"},
        )
        self.assertContains(response, "Ласкаво просимо до FIFAkumpels")
        self.assertContains(response, "Приватна спільнота лише для друзів")
        self.assertContains(response, 'href="/accounts/terms/?lang=uk" class="active"')

        response = self.client.get(
            reverse("accounts:terms"),
            {"lang": "ru"},
        )
        self.assertContains(response, "Добро пожаловать в FIFAkumpels")
        self.assertContains(response, "Частное сообщество только для друзей")

        response = self.client.post(
            reverse("accounts:terms"),
            {"decision": "agree"},
        )
        self.assertRedirects(response, reverse("accounts:signup"))
        response = self.client.get(reverse("accounts:signup"))
        self.assertContains(response, "Create your account")
        self.assertNotContains(response, "Создайте свою учетную запись")

    def test_terms_use_developer_terminology(self):
        response = self.client.get(reverse("accounts:terms"), {"lang": "uk"})
        self.assertContains(response, "особисто знають розробника")
        self.assertContains(response, "зв’язатися з розробником")
        self.assertContains(response, "Приймаю та погоджуюсь")
        self.assertNotContains(response, "творц")

        response = self.client.get(reverse("accounts:terms"), {"lang": "ru"})
        self.assertContains(response, "лично знающих разработчика")
        self.assertContains(response, "Разработчик приложения не взимает")
        self.assertContains(response, "Разработчик не выступает")
        self.assertNotContains(response, "создател")
