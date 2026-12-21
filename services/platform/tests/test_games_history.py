"""Tests for the pages that look back at an organisation's games."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from pytest_django.asserts import assertContains, assertNotContains

from brainpint_platform.accounts.models import Organisation, User, Venue
from brainpint_platform.games import history
from brainpint_platform.games.models import Game, Standing

pytestmark = pytest.mark.django_db

HISTORY = "/games/"


def organisation_of(host: User) -> Organisation:
    """Find the host's organisation, which the fixture always gives.

    Args:
        host (User): The host.

    Returns:
        Organisation: Their organisation.
    """
    assert host.organisation is not None
    return host.organisation


def ended(
    host: User, title: str, *rows: tuple[str, int, int], days_ago: float = 1, **fields: object
) -> Game:
    """Make a game that has been recorded as finished.

    Args:
        host (User): The host whose organisation it belongs to.
        title (str): Its title.
        *rows (tuple[str, int, int]): Each player's nickname, score
            and rank.
        days_ago (float): How long ago it ended.
        **fields (object): Other fields to set, such as `venue`.

    Returns:
        Game: The game, with its standings.
    """
    assert host.organisation is not None
    game = Game.objects.create(
        organisation=host.organisation,
        title=title,
        code="BX4TK",
        outcome=Game.Outcome.FINISHED,
        ended_at=timezone.now() - timedelta(days=days_ago),
        player_count=len(rows),
        top_score=max((score for _, score, _ in rows), default=None),
        **fields,
    )
    Standing.objects.bulk_create(
        Standing(game=game, nickname=nickname, score=score, rank=rank)
        for nickname, score, rank in rows
    )
    return game


def test_the_history_is_at_its_address() -> None:
    """Links can be written by hand in the docs."""
    assert reverse("games:history") == HISTORY


def test_ended_games_are_listed_newest_first(host_client: Client, host: User) -> None:
    """Games still being played, or never started, aren't listed."""
    venue = Venue.objects.create(organisation=organisation_of(host), name="The back room")
    ended(host, "Older", ("Ali", 2, 1), days_ago=3)
    ended(host, "Newer", ("Zoë", 7, 1), ("Sam", 7, 1), ("Kim", 1, 3), venue=venue)
    assert host.organisation is not None
    Game.objects.create(organisation=host.organisation, title="Still going", code="AAAAA")

    response = host_client.get(HISTORY)

    content = response.content.decode()
    assert content.index("Newer") < content.index("Older")
    assertNotContains(response, "Still going")
    assertContains(response, "at The back room")
    assertContains(response, "3 players")
    assertContains(response, "won by Sam and Zoë\n")
    assertContains(response, "with 7 points")
    assertContains(response, "won by Ali\n              with 2 points", html=False)


def test_a_game_ended_early_is_marked(host_client: Client, host: User) -> None:
    """It has no winner to show."""
    game = ended(host, "Cut short")
    Game.objects.filter(pk=game.pk).update(outcome=Game.Outcome.CANCELLED, player_count=None)

    response = host_client.get(HISTORY)

    assertContains(response, "Ended early")
    assertNotContains(response, "won by")


def test_a_game_nobody_played_has_no_winner(host_client: Client, host: User) -> None:
    """Zero players, and nobody named."""
    ended(host, "Empty room")

    response = host_client.get(HISTORY)

    assertContains(response, "0 players")
    assertNotContains(response, "won by")


def test_with_no_games_it_says_when_they_appear(host_client: Client) -> None:
    """A new host learns what to expect."""
    assertContains(host_client.get(HISTORY), "No games have ended yet")


def test_another_organisations_games_are_hidden(host: User, rival_client: Client) -> None:
    """Neither the list nor the page shows them."""
    game = ended(host, "Our quiz", ("Zoë", 7, 1))

    assertNotContains(rival_client.get(HISTORY), "Our quiz")
    assert rival_client.get(reverse("games:result", kwargs={"pk": game.pk})).status_code == 404


def test_signing_in_comes_first(client: Client, host: User) -> None:
    """Nobody signed out sees any game."""
    game = ended(host, "Our quiz", ("Zoë", 7, 1))

    for url in (HISTORY, reverse("games:result", kwargs={"pk": game.pk})):
        assert client.get(url).status_code == 302


def test_the_history_comes_in_pages(
    host_client: Client, host: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A busy pub's games are split up, with links between pages."""
    monkeypatch.setattr(history, "PER_PAGE", 2)
    for number in range(5):
        ended(host, f"Quiz {number}", days_ago=number + 1)

    first = host_client.get(HISTORY)
    last = host_client.get(HISTORY, {"page": "3"})

    assertContains(first, "Page 1 of 3")
    assertContains(first, "Quiz 1")
    assertNotContains(first, "Quiz 2")
    assertContains(first, "Older games")
    assertNotContains(first, "Newer games")
    assertContains(last, "Quiz 4")
    assertContains(last, "Newer games")
    assertContains(host_client.get(HISTORY, {"page": "x"}), "Page 1 of 3")


def test_the_history_takes_the_same_queries_however_many_games(
    host_client: Client, host: User
) -> None:
    """Each game's winner and venue come with the list."""
    venue = Venue.objects.create(organisation=organisation_of(host), name="Bar")
    ended(host, "One", ("Zoë", 7, 1), venue=venue)
    with CaptureQueriesContext(connection) as few:
        host_client.get(HISTORY)
    for number in range(5):
        ended(host, f"More {number}", ("Sam", 2, 1), ("Kim", 1, 2), venue=venue)

    with CaptureQueriesContext(connection) as many:
        host_client.get(HISTORY)

    assert len(many) == len(few)


def test_a_finished_game_shows_its_leaderboard(host_client: Client, host: User) -> None:
    """Tied players share a place, and are listed by name."""
    game = ended(host, "Friday quiz", ("Zoë", 7, 1), ("Sam", 7, 1), ("Kim", 1, 3))

    response = host_client.get(reverse("games:result", kwargs={"pk": game.pk}))

    assertContains(response, "<caption>Final leaderboard</caption>", html=True)
    assertContains(
        response,
        '<tr><td>1</td><th scope="row">Sam</th><td>7</td></tr>'
        '<tr><td>1</td><th scope="row">Zoë</th><td>7</td></tr>'
        '<tr><td>3</td><th scope="row">Kim</th><td>1</td></tr>',
        html=True,
    )
    assertContains(response, f'href="{HISTORY}"')


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"outcome": "", "ended_at": None}, "hasn't ended yet"),
        ({"outcome": "cancelled"}, "ended early, so it has no final leaderboard"),
        ({"ended_at": timezone.now() - timedelta(days=91)}, "deleted 90 days"),
        ({"player_count": 0, "top_score": None}, "Nobody played"),
    ],
    ids=["not-ended", "ended-early", "forgotten", "empty"],
)
def test_a_game_without_a_leaderboard_says_why(
    host_client: Client, host: User, change: dict[str, object], says: str
) -> None:
    """Each reason has its own words, and no table.

    Args:
        host_client (Client): Signed in as the host.
        host (User): The host.
        change (dict[str, object]): What differs from a finished game.
        says (str): Words the page should have.
    """
    rows = () if change.get("player_count") == 0 else (("Zoë", 7, 1),)
    game = ended(host, "Friday quiz", *rows)
    Game.objects.filter(pk=game.pk).update(**change)

    response = host_client.get(reverse("games:result", kwargs={"pk": game.pk}))

    assertContains(response, says)
    assertNotContains(response, "<table>")


def test_a_forgotten_game_keeps_its_summary(host_client: Client, host: User) -> None:
    """The number of players and top score outlive the names."""
    game = ended(host, "Long ago", ("Zoë", 7, 1), ("Sam", 3, 2), days_ago=100)
    Standing.objects.filter(game=game).delete()

    response = host_client.get(reverse("games:result", kwargs={"pk": game.pk}))

    assertContains(response, "2 players; the top score was\n      7.", html=False)


def test_the_home_page_leads_to_the_history(host_client: Client) -> None:
    """Hosts can find it."""
    assertContains(host_client.get(reverse("accounts:home")), f'href="{HISTORY}"')
