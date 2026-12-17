"""Tests that games and events survive being written as JSON."""

import json

import pytest
from game_driver import START
from game_strategies import History, histories
from hypothesis import given, settings
from pydantic import ValidationError

from brainpint_adapters.codec import decode_event, decode_state, encode_event, encode_state
from game_core.events import GameCreated
from game_core.rules import Accepted
from game_core.snapshot import GameSnapshot
from game_core.state import GameState


@settings(deadline=None, max_examples=50)
@given(histories())
def test_every_state_and_event_comes_back_the_same(history: History) -> None:
    """Random games cover every phase, setting and kind of event.

    Args:
        history (History): A random game.
    """
    for state in history.states:
        assert decode_state(encode_state(state)) == state
    for step in history.steps:
        if isinstance(step.outcome, Accepted):
            for event in step.outcome.events:
                assert decode_event(encode_event(event)) == event


def test_a_new_game_event_comes_back_the_same(snapshot: GameSnapshot) -> None:
    """The one event that random games don't have.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    event = GameCreated(game_id="game-1", seq=0, at=START, snapshot=snapshot)

    assert decode_event(encode_event(event)) == event


def test_a_damaged_game_is_refused(snapshot: GameSnapshot) -> None:
    """The game core's own checks run again on reading.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    game = json.loads(encode_state(GameState(snapshot=snapshot)))
    game["snapshot"]["rounds"][0]["questions"][0]["correct_option_id"] = "z"

    with pytest.raises(ValidationError, match="has no right option"):
        decode_state(json.dumps(game).encode())
