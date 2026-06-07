from django.urls import path

from . import views


app_name = "tournament"

urlpatterns = [
    path("", views.index, name="index"),
    path("groups/", views.groups, name="groups"),
    path("knockouts/", views.knockouts, name="knockouts"),
]
