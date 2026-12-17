"""Pages for starting a game and showing it on the big screen.

As with quizzes, another organisation's game is reported as not found.
"""

import logging
import uuid

import segno
from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from redis.exceptions import RedisError

from brainpint_platform.accounts.access import host_organisation
from brainpint_platform.games import live
from brainpint_platform.games.forms import StartGameForm
from brainpint_platform.games.models import Game
from brainpint_platform.games.opening import QuizNotReadyError, open_game, problems
from brainpint_platform.games.screen import Screen, Stage, show
from brainpint_platform.quizzes.views import get_quiz
from game_core.inputs import StartGame
from game_core.ports import StaleGameError
from game_core.rules import Refusal, Rejected
from game_core.service import GameNotFoundError

logger = logging.getLogger(__name__)


def _unavailable(request: HttpRequest) -> HttpResponse:
    """Say that games can't be reached just now.

    Call it while handling the error, which it logs.

    Args:
        request (HttpRequest): The request that failed.

    Returns:
        HttpResponse: A short page, with status 503.
    """
    logger.exception("Games can't be reached")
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
            return redirect("games:screen", pk=game.pk)
        except QuizNotReadyError as error:
            found = error.problems
        except RedisError:
            return _unavailable(request)
    context = {"quiz": quiz, "form": form, "problems": found or problems(quiz)}
    return render(request, "games/start.html", context)


def get_game(request: HttpRequest, pk: uuid.UUID) -> Game:
    """Fetch one of the signed-in host's organisation's games.

    Args:
        request (HttpRequest): The request.
        pk (uuid.UUID): The game's ID, from the URL.

    Returns:
        Game: The game's record, with its venue.

    Raises:
        Http404: If no game with that ID belongs to the organisation.
    """
    return get_object_or_404(
        Game.objects.select_related("venue"), pk=pk, organisation=host_organisation(request)
    )


def _context(request: HttpRequest, game: Game, shown: Screen) -> dict[str, object]:
    """Gather what the big screen's templates need.

    Args:
        request (HttpRequest): The request.
        game (Game): The game's record.
        shown (Screen): What to show.

    Returns:
        dict[str, object]: The template context.
    """
    context: dict[str, object] = {"game": game, "screen": shown}
    if shown.stage is Stage.LOBBY:
        join_url = f"{settings.PLAYER_URL}/join/{game.code}"
        # An image, not a link: phones point their camera at it. It is
        # always dark on white, as many phones can't read the reverse.
        qr = segno.make_qr(join_url).svg_data_uri(scale=8, dark="#000", light="#fff")
        address = f"{settings.PLAYER_URL}/join".partition("://")[2]
        context |= {"join_address": address, "join_url": join_url, "qr": qr}
    return context


def _show_screen(request: HttpRequest, game: Game, message: str = "") -> HttpResponse:
    """Show a game's big screen as it is now, as a whole page.

    Args:
        request (HttpRequest): The request.
        game (Game): The game's record.
        message (str): Something to tell the host, if anything.

    Returns:
        HttpResponse: The page, or a note that the game is gone.

    Raises:
        RedisError: If Redis can't be reached.
    """
    state = live.load(str(game.pk))
    if state is None:
        return render(request, "games/expired.html", {"game": game})
    context = _context(request, game, show(state, timezone.now()))
    return render(request, "games/screen.html", context | {"message": message})


@require_GET
def screen(request: HttpRequest, pk: uuid.UUID) -> HttpResponse:
    """Show a game to the room, from the lobby to the final results.

    Args:
        request (HttpRequest): A GET from a host.
        pk (uuid.UUID): The game's ID, from the URL.

    Returns:
        HttpResponse: The page, or a note that the game is gone.

    Raises:
        Http404: If no game with that ID belongs to the organisation.
    """
    game = get_game(request, pk)
    try:
        return _show_screen(request, game)
    except RedisError:
        return _unavailable(request)


@login_not_required  # It answers for itself: see below.
@require_GET
def screen_now(request: HttpRequest, pk: uuid.UUID) -> HttpResponse:
    """Give the big screen what it should show now, if that's new.

    HTMX asks for this every second.

    Args:
        request (HttpRequest): A GET from the big screen, with "seen"
            as the key of what it is showing.
        pk (uuid.UUID): The game's ID, from the URL.

    Returns:
        HttpResponse: The new screen; or nothing, with status 204, if
            it would look the same; or 503, which HTMX ignores, if
            Redis can't be reached.

    Raises:
        Http404: If no game with that ID belongs to the organisation.
    """
    # A redirect to the sign-in page would put it inside the screen.
    # Loading the page again leads there properly, and says so when a
    # game has expired.
    again = HttpResponse(headers={"HX-Refresh": "true"})
    if not request.user.is_authenticated:
        return again
    game = get_game(request, pk)
    try:
        state = live.load(str(game.pk))
    except RedisError as error:
        # One line, not a whole traceback, as it may come every second.
        logger.warning("The big screen can't reach Redis: %s", type(error).__name__)
        return HttpResponse(status=503)
    if state is None:
        return again
    shown = show(state, timezone.now())
    if request.GET.get("seen") == shown.key:
        return HttpResponse(status=204)
    return render(request, "games/_screen.html", _context(request, game, shown))


@require_POST
def begin(request: HttpRequest, pk: uuid.UUID) -> HttpResponse:
    """Leave the lobby and show the first round. Timers do the rest.

    Args:
        request (HttpRequest): A POST, with no fields.
        pk (uuid.UUID): The game's ID, from the URL.

    Returns:
        HttpResponse: A redirect to the big screen; or the lobby again,
            if nobody has joined yet.

    Raises:
        Http404: If no game with that ID belongs to the organisation.
    """
    game = get_game(request, pk)
    try:
        outcome = live.apply(str(game.pk), StartGame(at=timezone.now()))
        if isinstance(outcome, Rejected) and outcome.reason is Refusal.NO_PLAYERS:
            return _show_screen(request, game, "Nobody has joined yet.")
    except GameNotFoundError:
        pass  # The big screen's page says that it's over.
    except RedisError, StaleGameError:
        return _unavailable(request)
    # Pressing the button twice comes here too, and does no harm.
    return redirect("games:screen", pk=game.pk)
