"""Top-level URL routes for the platform."""

from django.contrib import admin
from django.urls import include, path

from brainpint_platform import views
from brainpint_platform.questions.views import credits_page

urlpatterns = [
    path("healthz", views.healthz, name="healthz"),
    path("admin/", admin.site.urls),
    path("", include("brainpint_platform.accounts.urls")),
    path("quizzes/", include("brainpint_platform.quizzes.urls")),
    path("games/", include("brainpint_platform.games.urls")),
    path("questions/", include("brainpint_platform.questions.urls")),
    path("credits/", credits_page, name="credits"),
]
