from django.contrib import admin
from django.urls import include, path

from accounts import views


urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("accounts/", include("accounts.urls")),
    path("standings/", include("tournament.urls")),
]
