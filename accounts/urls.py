from django.urls import path

from . import views


app_name = "accounts"

urlpatterns = [
    path("terms/", views.terms, name="terms"),
    path("signup/", views.signup, name="signup"),
    path("signup/pending/", views.signup_pending, name="signup-pending"),
    path("signup/admin/verify/", views.verify_admin, name="verify-admin"),
    path("signup/admin/resend/", views.resend_admin_code, name="resend-admin-code"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("language/", views.set_language, name="set-language"),
    path("forgot-password/", views.forgot_password, name="forgot-password"),
    path("admin/", views.admin_panel, name="admin-panel"),
    path("admin/update-data/", views.update_data, name="update-data"),
    path(
        "admin/export/summary.xlsx",
        views.export_outcomes_summary,
        name="export-outcomes-summary",
    ),
    path(
        "admin/export/detailed.xlsx",
        views.export_outcomes_detailed,
        name="export-outcomes-detailed",
    ),
    path("admin/approve-user/", views.approve_user, name="approve-user"),
    path("settings/", views.settings_view, name="settings"),
    path(
        "settings/time-zone/",
        views.update_time_zone,
        name="update-time-zone",
    ),
    path(
        "settings/bet-reminders/",
        views.update_bet_reminders,
        name="update-bet-reminders",
    ),
    path("settings/change-password/", views.change_password, name="change-password"),
]
