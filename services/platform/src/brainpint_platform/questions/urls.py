"""URL routes for hosts' own packs and questions."""

from django.urls import path

from brainpint_platform.questions import views

app_name = "questions"

urlpatterns = [
    path("", views.pack_list, name="packs"),
    path("packs/new/", views.pack_create, name="pack_create"),
    path("packs/<int:pk>/", views.pack_detail, name="pack"),
    path("packs/<int:pk>/settings/", views.pack_settings, name="pack_settings"),
    path("packs/<int:pk>/questions/new/", views.question_create, name="question_create"),
    path("<int:pk>/", views.question_update, name="question"),
    path("<int:pk>/delete/", views.question_delete, name="question_delete"),
]
