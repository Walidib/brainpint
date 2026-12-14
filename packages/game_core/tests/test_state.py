"""Tests for the game state and the look-ups it offers."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from game_core.snapshot import GameSnapshot
from game_core.state import TIME_ALLOWANCES, Answer, GameState, Phase, Player


def test_a_new_game_is_an_empty_lobby(snapshot: GameSnapshot) -> None:
    """A state needs only a snapshot to begin.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    state = GameState(snapshot=snapshot)

    assert (state.phase, state.version, state.players) == (Phase.LOBBY, 0, ())
    assert state.phase_started_at is None


def test_the_current_round_and_question_follow_the_indexes(snapshot: GameSnapshot) -> None:
    """The indexes pick out the round, then the question within it.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    state = GameState(snapshot=snapshot, question_index=1)

    assert state.current_round is snapshot.rounds[0]
    assert state.current_question is snapshot.rounds[0].questions[1]
    assert replace(state, round_index=1, question_index=0).current_round is snapshot.rounds[1]


def test_players_and_answers_are_found_by_player_id(snapshot: GameSnapshot) -> None:
    """Someone who hasn't joined or answered gives None.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    sam = Player(player_id="p1", nickname="Sam")
    answer = Answer(player_id="p1", option_id="a", at=datetime(2026, 12, 14, 20, 0, tzinfo=UTC))
    state = GameState(snapshot=snapshot, players=(sam,), answers=(answer,))

    assert state.player("p1") is sam
    assert state.player("p2") is None
    assert state.answer_from("p1") is answer
    assert state.answer_from("p2") is None


def test_only_finished_and_cancelled_games_are_over() -> None:
    """Every other phase can still change."""
    assert {phase for phase in Phase if phase.is_over} == {Phase.FINISHED, Phase.CANCELLED}


def test_extra_time_is_one_of_the_allowances_on_offer() -> None:
    """Stored data could hold any number, so it is checked."""
    assert TIME_ALLOWANCES == (0, 50, 100, 200)
    with pytest.raises(ValueError, match="Extra time must be one of"):
        Player(player_id="p1", nickname="Sam", time_allowance=75)  # type: ignore[arg-type]
