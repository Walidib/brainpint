"""URL routes for games, under the "games" namespace."""

from django.urls import path

from brainpint_platform.games import views

app_name = "games"

urlpatterns = [
    path("start/<int:quiz_pk>/", views.start, name="start"),
    path("<uuid:pk>/", views.lobby, name="lobby"),
    path("<uuid:pk>/begin/", views.begin, name="begin"),
]
