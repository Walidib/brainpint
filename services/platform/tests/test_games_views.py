"""Tests for the pages that start a game and show its lobby."""

import pytest
import segno
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from pytest_django import Settings
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects
from redis import Redis

from brainpint_platform.accounts.models import Organisation, User, Venue
from brainpint_platform.games import live
from brainpint_platform.games.models import Game
from brainpint_platform.games.opening import open_game
from brainpint_platform.quizzes.models import Quiz
from game_core.inputs import EndGame, JoinGame
from game_core.state import Phase

pytestmark = pytest.mark.django_db

# An address where no Redis is listening.
NO_REDIS = "redis://127.0.0.1:1/0"


def start_url(quiz: Quiz) -> str:
    """Give the address of a quiz's start page.

    Args:
        quiz (Quiz): The quiz.

    Returns:
        str: The path.
    """
    return reverse("games:start", kwargs={"quiz_pk": quiz.pk})


def lobby_url(game: Game) -> str:
    """Give the address of a game's lobby.

    Args:
        game (Game): The game.

    Returns:
        str: The path.
    """
    return reverse("games:lobby", kwargs={"pk": game.pk})


def test_starting_a_game_stores_it_and_shows_the_code_and_qr_code(
    redis: Redis, host_client: Client, host: User, ready_quiz: Quiz
) -> None:
    """The "done when" of BP-030, from the button to the lobby.

    Args:
        redis (Redis): The test's corner of Redis.
        host_client (Client): The host's browser.
        host (User): The host.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    assertContains(host_client.get(start_url(ready_quiz)), "Open the lobby")

    response = host_client.post(start_url(ready_quiz))

    game = Game.objects.get()
    assertRedirects(response, lobby_url(game))
    assert (game.quiz, game.venue, game.created_by) == (ready_quiz, None, host)
    state = live.load(str(game.pk))
    assert state is not None
    assert state.phase is Phase.LOBBY
    assert [len(round_.questions) for round_ in state.snapshot.rounds] == [2, 1]
    page = host_client.get(lobby_url(game))
    assertContains(page, f'<p class="code">{game.code}</p>', html=True)
    assertContains(page, "testserver/join")
    join_url = f"http://testserver/join/{game.code}"
    assertContains(page, f'alt="QR code that opens {join_url}"')
    expected = segno.make_qr(join_url).svg_data_uri(scale=8, dark="#000", light="#fff")
    assert page.context["qr"] == expected


def test_the_quiz_pages_lead_to_the_start_page(host_client: Client, ready_quiz: Quiz) -> None:
    """Both the list and the builder have the link.

    Args:
        host_client (Client): The host's browser.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    builder = reverse("quizzes:builder", kwargs={"pk": ready_quiz.pk})
    for page in (reverse("quizzes:list"), builder):
        assertContains(host_client.get(page), f'href="{start_url(ready_quiz)}"')


def test_a_quiz_with_problems_cannot_be_started(host_client: Client, quiz: Quiz) -> None:
    """The page says what to fix, and offers no button.

    Args:
        host_client (Client): The host's browser.
        quiz (Quiz): A quiz whose only round is empty.
    """
    for response in (host_client.get(start_url(quiz)), host_client.post(start_url(quiz))):
        assertContains(response, "Round 1 (Mixed bag) has no questions.")
        assertNotContains(response, "Open the lobby")
    assert not Game.objects.exists()


def test_a_game_can_be_at_a_venue(
    redis: Redis, host_client: Client, organisation: Organisation, ready_quiz: Quiz
) -> None:
    """The host picks one of their own, and the lobby shows it.

    Args:
        redis (Redis): The test's corner of Redis.
        host_client (Client): The host's browser.
        organisation (Organisation): The host's organisation.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    assertNotContains(host_client.get(start_url(ready_quiz)), 'name="venue"')
    venue = Venue.objects.create(organisation=organisation, name="The Snug")
    assertContains(host_client.get(start_url(ready_quiz)), "The Snug")

    response = host_client.post(start_url(ready_quiz), {"venue": venue.pk}, follow=True)

    assert Game.objects.get().venue == venue
    assertContains(response, "at The Snug")


def test_another_organisations_venue_is_refused(
    redis: Redis, host_client: Client, organisation: Organisation, ready_quiz: Quiz
) -> None:
    """Editing the form can't reach it, and its name isn't shown.

    Args:
        redis (Redis): The test's corner of Redis.
        host_client (Client): The host's browser.
        organisation (Organisation): The host's organisation.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    Venue.objects.create(organisation=organisation, name="The Snug")
    crown = Organisation.objects.create(name="The Crown")
    theirs = Venue.objects.create(organisation=crown, name="Crown Cellar")

    response = host_client.post(start_url(ready_quiz), {"venue": theirs.pk})

    assertContains(response, "Select a valid choice")
    assertNotContains(response, "Crown Cellar")
    assert not Game.objects.exists()


def test_another_organisation_finds_nothing(
    redis: Redis, rival_client: Client, host: User, ready_quiz: Quiz
) -> None:
    """Neither the quiz nor the game exists, as far as they know.

    Args:
        redis (Redis): The test's corner of Redis.
        rival_client (Client): Another organisation's browser.
        host (User): The host.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    game = open_game(ready_quiz, host=host)

    assert rival_client.get(start_url(ready_quiz)).status_code == 404
    assert rival_client.post(start_url(ready_quiz)).status_code == 404
    assert rival_client.get(lobby_url(game)).status_code == 404
    assert Game.objects.count() == 1


def test_signing_in_comes_first(client: Client, ready_quiz: Quiz) -> None:
    """A visitor is sent to the sign-in page.

    Args:
        client (Client): A browser with nobody signed in.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    response = client.post(start_url(ready_quiz))

    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:sign_in"))
    assert not Game.objects.exists()


def test_an_expired_game_is_over(
    redis: Redis, settings: Settings, host_client: Client, host: User, ready_quiz: Quiz
) -> None:
    """Its code no longer works, so it isn't shown.

    Args:
        redis (Redis): The test's corner of Redis.
        settings (Settings): Has the test's key prefix.
        host_client (Client): The host's browser.
        host (User): The host.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    game = open_game(ready_quiz, host=host)
    redis.delete(f"{settings.REDIS_PREFIX}:game:{game.pk}")

    response = host_client.get(lobby_url(game))

    assertContains(response, "This game is over")
    assertNotContains(response, game.code)


def test_a_redis_that_is_down_is_explained(
    redis: Redis, settings: Settings, host_client: Client, host: User, ready_quiz: Quiz
) -> None:
    """Both pages say to try again, and no new game is recorded.

    Args:
        redis (Redis): The test's corner of Redis.
        settings (Settings): Points at a Redis that isn't there.
        host_client (Client): The host's browser.
        host (User): The host.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    game = open_game(ready_quiz, host=host)
    settings.REDIS_URL = NO_REDIS

    for response in (host_client.post(start_url(ready_quiz)), host_client.get(lobby_url(game))):
        assertContains(response, "try again", status_code=503)
    assert Game.objects.count() == 1


def begin_url(game: Game) -> str:
    """Give the address that a lobby's button posts to.

    Args:
        game (Game): The game.

    Returns:
        str: The path.
    """
    return reverse("games:begin", kwargs={"pk": game.pk})


def test_the_host_begins_the_game(
    redis: Redis, settings: Settings, host_client: Client, host: User, ready_quiz: Quiz
) -> None:
    """The first round shows, and an alarm is set for what follows.

    Args:
        redis (Redis): The test's corner of Redis.
        settings (Settings): Has the test's key prefix.
        host_client (Client): The host's browser.
        host (User): The host.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    game = open_game(ready_quiz, host=host)
    live.apply(str(game.pk), JoinGame(at=timezone.now(), player_id="p1", nickname="Zoë"))
    assertContains(host_client.get(lobby_url(game)), "Begin the game")

    response = host_client.post(begin_url(game), follow=True)

    assertRedirects(response, lobby_url(game))
    assertContains(response, "The game has begun.")
    assertNotContains(response, "Begin the game")
    state = live.load(str(game.pk))
    assert state is not None
    assert state.phase is Phase.ROUND_INTRO
    assert redis.zrange(f"{settings.REDIS_PREFIX}:alarms", 0, -1) == [str(game.pk).encode()]
    # A second press changes nothing.
    assertRedirects(host_client.post(begin_url(game)), lobby_url(game))
    assert live.load(str(game.pk)) == state


def test_a_game_needs_a_player_to_begin(
    redis: Redis, host_client: Client, host: User, ready_quiz: Quiz
) -> None:
    """The host is told, and can press the button again.

    Args:
        redis (Redis): The test's corner of Redis.
        host_client (Client): The host's browser.
        host (User): The host.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    game = open_game(ready_quiz, host=host)

    response = host_client.post(begin_url(game))

    assertContains(response, "Nobody has joined yet.")
    assertContains(response, "Begin the game")


def test_a_finished_game_has_no_code_to_join_with(
    redis: Redis, host_client: Client, host: User, ready_quiz: Quiz
) -> None:
    """Its lobby says that it has finished.

    Args:
        redis (Redis): The test's corner of Redis.
        host_client (Client): The host's browser.
        host (User): The host.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    game = open_game(ready_quiz, host=host)
    live.apply(str(game.pk), EndGame(at=timezone.now()))

    response = host_client.get(lobby_url(game))

    assertContains(response, "This game has finished.")
    assertNotContains(response, game.code)


def test_beginning_can_fail(
    redis: Redis,
    settings: Settings,
    host_client: Client,
    rival_client: Client,
    host: User,
    ready_quiz: Quiz,
) -> None:
    """The game isn't theirs, has gone, or Redis is down.

    Args:
        redis (Redis): The test's corner of Redis.
        settings (Settings): Has the test's key prefix.
        host_client (Client): The host's browser.
        rival_client (Client): Another organisation's browser.
        host (User): The host.
        ready_quiz (Quiz): A quiz of two rounds.
    """
    game = open_game(ready_quiz, host=host)
    assert rival_client.post(begin_url(game)).status_code == 404
    assert host_client.get(begin_url(game)).status_code == 405

    redis.delete(f"{settings.REDIS_PREFIX}:game:{game.pk}")
    assertContains(host_client.post(begin_url(game), follow=True), "This game is over")

    settings.REDIS_URL = NO_REDIS
    assertContains(host_client.post(begin_url(game)), "try again", status_code=503)
