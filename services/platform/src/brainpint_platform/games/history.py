"""Pages for looking back at an organisation's games.

As with quizzes, another organisation's game is reported as not found.
"""

import uuid

from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET

from brainpint_platform.accounts.access import host_organisation
from brainpint_platform.games.models import Game, Standing
from brainpint_platform.games.results import KEEP_LEADERBOARD, is_forgotten

# How many games one page of the history shows.
PER_PAGE = 25


@require_GET
def history(request: HttpRequest) -> HttpResponse:
    """List the organisation's games that have ended, newest first.

    Args:
        request (HttpRequest): A GET from a host, with an optional
            "page" number.

    Returns:
        HttpResponse: The list page.
    """
    games = (
        Game.objects.filter(organisation=host_organisation(request))
        .exclude(outcome="")
        .select_related("venue")
        .prefetch_related(
            Prefetch("standings", queryset=Standing.objects.filter(rank=1), to_attr="winners")
        )
        .order_by("-ended_at")
    )
    page = Paginator(games, PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "games/history.html", {"page": page})


@require_GET
def result(request: HttpRequest, pk: uuid.UUID) -> HttpResponse:
    """Show one game's final leaderboard.

    Args:
        request (HttpRequest): A GET from a host.
        pk (uuid.UUID): The game's ID, from the URL.

    Returns:
        HttpResponse: The page. It says so if the game hasn't ended,
            was ended early, or is old enough that its leaderboard has
            been deleted.

    Raises:
        Http404: If no game with that ID belongs to the organisation.
    """
    game = get_object_or_404(
        Game.objects.select_related("venue"), pk=pk, organisation=host_organisation(request)
    )
    context = {
        "game": game,
        "standings": game.standings.all(),
        "forgotten": is_forgotten(game, timezone.now()),
        "keep_days": KEEP_LEADERBOARD.days,
    }
    return render(request, "games/result.html", context)
