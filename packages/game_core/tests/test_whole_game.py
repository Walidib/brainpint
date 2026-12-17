"""Play whole games, from the lobby to the final leaderboard."""

from dataclasses import replace

import pytest
from game_driver import Driver, clock

from game_core.events import FinalStanding, GameFinished
from game_core.rules import Refusal
from game_core.snapshot import GameSnapshot, Pacing
from game_core.state import Phase
from game_core.views import big_screen_view

# Everything that happens after the lobby in the two-round test game,
# when Sam and Ali answer every question.
_QUESTION = ["question.opened", "answer.submitted", "answer.submitted", "question.closed"]
WHOLE_GAME = [
    "game.started",
    "round.started",
    *_QUESTION,
    *_QUESTION,
    "round.started",
    *_QUESTION,
    "game.finished",
]


@pytest.mark.parametrize("pacing", list(Pacing))
def test_a_whole_game(snapshot: GameSnapshot, pacing: Pacing) -> None:
    """Every pacing tells the same story; only who moves it on differs.

    A phase with a deadline is ended by a tick on time, as the runner
    would; a phase without one is ended by the host.

    Args:
        snapshot (GameSnapshot): A playable game.
        pacing (Pacing): What moves the game on.
    """
    settings = replace(snapshot.settings, pacing=pacing)
    game = Driver(replace(snapshot, settings=settings, league_id="league-1"))
    game.join("p1", nickname="Sam", member_id="m1")
    game.join("p2", nickname="Ali", extra=50)
    game.events.clear()
    now = 0.0
    game.start(now)

    while not game.state.phase.is_over:
        if game.state.phase is Phase.QUESTION_OPEN:
            question_id = game.state.current_question.question_id
            game.answer("p1", "a", now + 1)
            game.answer("p2", "a" if question_id == "q1" else "b", now + 2)
            now += 2
        due = game.due()
        if due is None:
            now += 30
            assert game.advance(now) is None
        else:
            now = due
            waiting = game.state
            game.tick(now)
            # Without this, a tick that did nothing would loop forever.
            assert game.state is not waiting

    assert game.state.phase is Phase.FINISHED
    assert game.event_types() == WHOLE_GAME
    assert game.events[-1] == GameFinished(
        game_id="game-1",
        seq=game.state.version,
        at=clock(now),
        standings=(
            FinalStanding(player_id="p1", nickname="Sam", member_id="m1", score=3, rank=1),
            FinalStanding(player_id="p2", nickname="Ali", member_id=None, score=1, rank=2),
        ),
        league_id="league-1",
    )
    assert len({event.key for event in game.events}) == len(game.events)
    final = big_screen_view(game.state)
    assert [row.nickname for row in final.leaderboard] == ["Sam", "Ali"]
    assert (final.round, final.question, game.due()) == (None, None, None)
    assert game.join("p3") is Refusal.GAME_OVER


def test_a_game_nobody_answers_still_finishes(game: Driver) -> None:
    """The timers alone carry it to the end, on 0 points.

    Args:
        game (Driver): An empty lobby.
    """
    game.join("p1")
    game.start(0)

    while (due := game.due()) is not None:
        waiting = game.state
        game.tick(due)
        assert game.state is not waiting

    # Two intros of 5 seconds, 3 questions of 20 + 8, 1 leaderboard.
    assert game.state.phase is Phase.FINISHED
    assert game.events[-1].at == clock(2 * 5 + 3 * (20 + 8) + 8)
