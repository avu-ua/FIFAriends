from django.urls import path

from . import views


app_name = "tournament"

urlpatterns = [
    path("info/", views.info, name="info"),
    path("standings/", views.index, name="index"),
    path("standings/groups/", views.groups, name="groups"),
    path("standings/knockouts/", views.knockouts, name="knockouts"),
    path("schedules/", views.schedules, name="schedules"),
    path("rankings/", views.rankings, name="rankings"),
    path("rules/", views.rules, name="rules"),
    path("open-biddings/", views.open_biddings, name="open-biddings"),
    path("outcomes/", views.outcomes, name="outcomes"),
    path("outcomes/pending-bids/", views.pending_bids, name="pending-bids"),
    path("outcomes/played-bids/", views.played_bids, name="played-bids"),
]
