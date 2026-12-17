"""Pages for starting a game and showing its lobby.

As with quizzes, another organisation's game is reported as not found.
"""

import logging
import uuid

import segno
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods
from redis.exceptions import RedisError

from brainpint_platform.accounts.access import host_organisation
from brainpint_platform.games import live
from brainpint_platform.games.forms import StartGameForm
from brainpint_platform.games.models import Game
from brainpint_platform.games.opening import QuizNotReadyError, open_game, problems
from brainpint_platform.quizzes.views import get_quiz

logger = logging.getLogger(__name__)


def _unavailable(request: HttpRequest) -> HttpResponse:
    """Say that games can't be reached just now.

    Call it while handling the error, which it logs.

    Args:
        request (HttpRequest): The request that failed.

    Returns:
        HttpResponse: A short page, with status 503.
    """
    logger.exception("Redis can't be reached")
    return render(request, "games/unavailable.html", status=503)


@require_http_methods(["GET", "POST"])
def start(request: HttpRequest, quiz_pk: int) -> HttpResponse:
    """Show what a game needs, and on a POST open its lobby.

    Args:
        request (HttpRequest): A GET to show the page, or a POST with
            "venue" to open a game.
        quiz_pk (int): The quiz's ID, from the URL.

    Returns:
        HttpResponse: The page, listing what to fix if the quiz can't
            be played; or a redirect to the new game's lobby.

    Raises:
        Http404: If no quiz with that ID belongs to the organisation.
    """
    quiz = get_quiz(request, quiz_pk)
    posted = request.method == "POST"
    # With no venues there are no fields, so an empty POST is valid.
    form = StartGameForm(host_organisation(request), request.POST if posted else None)
    found: list[str] = []
    if posted and form.is_valid():
        venue = form.cleaned_data.get("venue")
        try:
            game = open_game(quiz, host=request.user, venue=venue)  # type: ignore[arg-type]
            return redirect("games:lobby", pk=game.pk)
        except QuizNotReadyError as error:
            found = error.problems
        except RedisError:
            return _unavailable(request)
    context = {"quiz": quiz, "form": form, "problems": found or problems(quiz)}
    return render(request, "games/start.html", context)


@require_GET
def lobby(request: HttpRequest, pk: uuid.UUID) -> HttpResponse:
    """Show players how to join: an address, a code and a QR code.

    Args:
        request (HttpRequest): A GET from a host.
        pk (uuid.UUID): The game's ID, from the URL.

    Returns:
        HttpResponse: The lobby, or a note that the game is gone.

    Raises:
        Http404: If no game with that ID belongs to the organisation.
    """
    game = get_object_or_404(
        Game.objects.select_related("venue"), pk=pk, organisation=host_organisation(request)
    )
    try:
        expired = live.load(str(game.pk)) is None
    except RedisError:
        return _unavailable(request)
    if expired:
        return render(request, "games/expired.html", {"game": game})
    join_url = request.build_absolute_uri(f"/join/{game.code}")
    context = {
        "game": game,
        "join_address": f"{request.get_host()}/join",
        "join_url": join_url,
        # An image, not a link: phones point their camera at it. It is
        # always dark on white, as many phones can't read the reverse.
        "qr": segno.make_qr(join_url).svg_data_uri(scale=8, dark="#000", light="#fff"),
    }
    return render(request, "games/lobby.html", context)
