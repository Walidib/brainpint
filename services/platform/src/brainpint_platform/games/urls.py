"""URL routes for games, under the "games" namespace."""

from django.urls import path

from brainpint_platform.games import history, views

app_name = "games"

urlpatterns = [
    path("", history.history, name="history"),
    path("<uuid:pk>/", history.result, name="result"),
    path("start/<int:quiz_pk>/", views.start, name="start"),
    path("<uuid:pk>/screen/", views.screen, name="screen"),
    path("<uuid:pk>/screen/now/", views.screen_now, name="screen_now"),
    path("<uuid:pk>/begin/", views.begin, name="begin"),
]
