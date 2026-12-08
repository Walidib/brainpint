"""URL routes for quizzes, under the "quizzes" namespace."""

from django.urls import path

from brainpint_platform.quizzes import views

app_name = "quizzes"

urlpatterns = [
    path("", views.quiz_list, name="list"),
    path("new/", views.quiz_create, name="create"),
    path("<int:pk>/", views.quiz_builder, name="builder"),
    path("<int:pk>/settings/", views.quiz_settings, name="settings"),
    path("<int:pk>/rounds/", views.round_add, name="round_add"),
    path("<int:pk>/rounds/<int:round_pk>/", views.round_update, name="round_update"),
    # Only "up" and "down" exist: the direction is fixed by the route,
    # not read from the URL, so nothing else can reach the view.
    path(
        "<int:pk>/rounds/<int:round_pk>/up/",
        views.round_move,
        {"direction": "up"},
        name="round_up",
    ),
    path(
        "<int:pk>/rounds/<int:round_pk>/down/",
        views.round_move,
        {"direction": "down"},
        name="round_down",
    ),
    path("<int:pk>/rounds/<int:round_pk>/delete/", views.round_delete, name="round_delete"),
    path("<int:pk>/rounds/<int:round_pk>/picker/", views.question_picker, name="picker"),
    path("<int:pk>/rounds/<int:round_pk>/questions/", views.question_add, name="question_add"),
    path(
        "<int:pk>/rounds/<int:round_pk>/questions/<int:entry_pk>/delete/",
        views.question_remove,
        name="question_remove",
    ),
    path("<int:pk>/rounds/<int:round_pk>/fill/", views.round_fill, name="round_fill"),
]
