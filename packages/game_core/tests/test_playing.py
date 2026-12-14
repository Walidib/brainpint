"""Tests for answering, deadlines, extra time and pacing.

In the test game a round's title shows for 5 seconds, a question for
20 and the reveal for 8. The `playing` fixture opens the first question
at second 5, so its base deadline is second 25.
"""

from dataclasses import replace

import pytest
from game_driver import Driver, clock

from game_core.events import AnswerSubmitted, QuestionClosed, QuestionOpened
from game_core.rules import Refusal
from game_core.scoring import LeaderboardRow, OptionCount
from game_core.snapshot import GameSnapshot, Pacing
from game_core.state import Phase, PlayerResult


def paced(snapshot: GameSnapshot, pacing: Pacing) -> Driver:
    """Open a lobby with two players and a given pacing.

    Args:
        snapshot (GameSnapshot): A playable game.
        pacing (Pacing): What moves the game on.

    Returns:
        Driver: The game, not yet started.
    """
    game = Driver(replace(snapshot, settings=replace(snapshot.settings, pacing=pacing)))
    game.join("p1")
    game.join("p2")
    return game


@pytest.fixture
def playing(snapshot: GameSnapshot) -> Driver:
    """Open the first question to two players, at second 5.

    Args:
        snapshot (GameSnapshot): A playable game.

    Returns:
        Driver: A timed game with its first question open.
    """
    game = paced(snapshot, Pacing.TIMED)
    game.start(0)
    game.tick(5)
    assert game.state.phase is Phase.QUESTION_OPEN
    return game


def test_opening_a_question_does_not_give_the_answer_away(playing: Driver) -> None:
    """The event has the prompt, the options and the base deadline.

    Args:
        playing (Driver): A game with its first question open.
    """
    question = playing.state.current_question
    assert playing.events[-1] == QuestionOpened(
        game_id="game-1",
        seq=playing.state.version,
        at=clock(5),
        round_index=0,
        question_index=0,
        question_id="q1",
        prompt=question.prompt,
        options=question.options,
        closes_at=clock(25),
    )


def test_an_answer_is_recorded_without_saying_what_it_was(playing: Driver) -> None:
    """The event leaves the option out.

    Args:
        playing (Driver): A game with its first question open.
    """
    assert playing.answer("p1", "b", 6) is None

    assert playing.events[-1] == AnswerSubmitted(
        game_id="game-1",
        seq=playing.state.version,
        at=clock(6),
        player_id="p1",
        question_id="q1",
    )


def test_wrong_answers_to_the_wrong_thing_are_refused(playing: Driver) -> None:
    """Each mistake has its own reason.

    Args:
        playing (Driver): A game with its first question open.
    """
    assert playing.answer("nobody", "a", 6) is Refusal.UNKNOWN_PLAYER
    assert playing.answer("p1", "a", 6, question_id="q2") is Refusal.WRONG_QUESTION
    assert playing.answer("p1", "z", 6) is Refusal.UNKNOWN_OPTION
    playing.tick(25)
    assert playing.answer("p1", "a", 26) is Refusal.WRONG_PHASE


def test_an_answer_on_the_deadline_counts_and_a_later_one_does_not(playing: Driver) -> None:
    """Even if the question hasn't been closed yet.

    Args:
        playing (Driver): A game with its first question open.
    """
    assert playing.answer("p1", "a", 25) is None
    assert playing.answer("p2", "a", 25.001) is Refusal.TOO_LATE


def test_the_last_answer_before_the_deadline_counts(playing: Driver) -> None:
    """A late change of mind is refused and the earlier one stands.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.answer("p1", "b", 6)
    playing.answer("p1", "a", 20)
    assert playing.answer("p1", "c", 26) is Refusal.TOO_LATE

    playing.tick(26)

    assert len(playing.state.answers) == 0
    assert playing.state.results[0].player_results == (
        PlayerResult(player_id="p1", option_id="a", correct=True),
        PlayerResult(player_id="p2", option_id=None, correct=False),
    )


def test_a_player_who_changes_their_answer_counts_once(playing: Driver) -> None:
    """One player answering twice isn't everyone having answered.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.answer("p1", "b", 6)
    playing.answer("p1", "a", 8)

    assert len(playing.state.answers) == 1
    assert playing.due() == 25


def test_sending_the_same_answer_again_changes_nothing(playing: Driver) -> None:
    """A phone can retry, and it doesn't restart the 3 seconds.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.answer("p1", "a", 6)
    playing.answer("p2", "a", 7)
    before = playing.state

    assert playing.answer("p2", "a", 9) is None

    assert playing.state is before
    assert playing.due() == 10


def test_a_question_closes_at_its_deadline_and_is_marked(playing: Driver) -> None:
    """The event has everything the reveal needs.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.answer("p1", "a", 6)
    before = playing.state
    playing.tick(24.999)
    assert playing.state is before

    playing.tick(25)

    assert playing.state.phase is Phase.QUESTION_CLOSED
    assert playing.events[-1] == QuestionClosed(
        game_id="game-1",
        seq=playing.state.version,
        at=clock(25),
        question_id="q1",
        correct_option_id="a",
        option_counts=(
            OptionCount(option_id="a", count=1),
            OptionCount(option_id="b", count=0),
            OptionCount(option_id="c", count=0),
        ),
        player_results=(
            PlayerResult(player_id="p1", option_id="a", correct=True),
            PlayerResult(player_id="p2", option_id=None, correct=False),
        ),
        leaderboard=(
            LeaderboardRow(player_id="p1", nickname="p1", score=1, rank=1),
            LeaderboardRow(player_id="p2", nickname="p2", score=0, rank=2),
        ),
    )


def test_three_seconds_to_change_once_everyone_has_answered(playing: Driver) -> None:
    """The last to answer can fix a mistake, which restarts the wait.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.answer("p1", "a", 6)
    assert playing.due() == 25
    playing.answer("p2", "b", 10)
    assert playing.due() == 13

    assert playing.answer("p2", "a", 12) is None

    assert playing.due() == 15
    assert playing.answer("p1", "b", 15.5) is Refusal.TOO_LATE
    playing.tick(15)
    assert playing.state.phase is Phase.QUESTION_CLOSED


def test_the_three_seconds_never_go_past_the_deadline(playing: Driver) -> None:
    """Answering at the last moment doesn't add time.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.answer("p1", "a", 6)
    playing.answer("p2", "a", 24)

    assert playing.due() == 25


def test_nobody_waits_for_time_that_is_not_needed(snapshot: GameSnapshot) -> None:
    """Extra time left over after answering doesn't hold the game up.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    game = Driver(snapshot)
    game.join("away")
    game.join("p2", extra=200)
    game.start(0)
    game.tick(5)
    assert game.due() == 65

    game.answer("p2", "b", 10)

    # Only "away" is still being waited for, until second 25.
    assert game.due() == 25
    assert game.answer("p2", "a", 24) is None
    assert game.due() == 27


def test_extra_time_is_kept_until_its_player_answers(snapshot: GameSnapshot) -> None:
    """After that, a missing player's lapsed time counts for nothing.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    game = Driver(snapshot)
    game.join("away")
    game.join("p2", extra=200)
    game.start(0)
    game.tick(5)
    game.tick(40)
    assert game.state.phase is Phase.QUESTION_OPEN

    game.answer("p2", "a", 41)

    assert game.due() == 44


def test_someone_joining_is_waited_for(playing: Driver) -> None:
    """They can answer the open question in the time that is left.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.answer("p1", "a", 6)
    playing.answer("p2", "a", 7)

    playing.join("late", 8)

    assert playing.due() == 25
    assert playing.answer("late", "a", 12) is None
    assert playing.due() == 15


@pytest.mark.parametrize(("extra", "deadline"), [(0, 25), (50, 35), (100, 45), (200, 65)])
def test_extra_time_is_added_to_one_players_deadline(
    snapshot: GameSnapshot, extra: int, deadline: int
) -> None:
    """The question waits for them; everyone else's time is the same.

    Args:
        snapshot (GameSnapshot): A playable game.
        extra (int): Their extra time, as a percentage.
        deadline (int): When their time runs out, in seconds.
    """
    game = Driver(snapshot)
    game.join("p1")
    game.join("p2", extra=extra)  # type: ignore[arg-type]
    game.start(0)
    game.tick(5)

    assert game.due() == deadline
    assert game.answer("p1", "a", 25.5) is Refusal.TOO_LATE
    assert game.answer("p2", "a", deadline) is None


def test_a_question_can_have_its_own_time(snapshot: GameSnapshot) -> None:
    """It replaces the game's 20 seconds.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    first = snapshot.rounds[0]
    longer = replace(first, questions=(replace(first.questions[0], seconds=60),))
    game = Driver(replace(snapshot, rounds=(longer,)))
    game.join("p1")
    game.start(0)
    game.tick(5)

    assert game.due() == 65


def test_a_late_tick_moves_on_one_step_and_costs_no_one_time(playing: Driver) -> None:
    """If the runner stalls, the next phase still runs in full.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.tick(500)
    assert playing.state.phase is Phase.QUESTION_CLOSED
    assert playing.due() == 508

    playing.tick(600)
    assert playing.state.current_question.question_id == "q2"
    assert playing.due() == 620


def test_timers_run_a_timed_game_not_the_host(playing: Driver) -> None:
    """Advance is refused in every phase that has a timer.

    Args:
        playing (Driver): A game with its first question open.
    """
    assert playing.advance(6) is Refusal.NOT_ALLOWED
    playing.tick(25)
    assert playing.advance(26) is Refusal.NOT_ALLOWED


def test_the_host_runs_every_step_of_a_host_game(snapshot: GameSnapshot) -> None:
    """Nothing is timed, so no answer is late and nothing closes alone.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    game = paced(snapshot, Pacing.HOST)
    game.start(0)
    game.tick(1_000)
    assert (game.state.phase, game.due()) == (Phase.ROUND_INTRO, None)

    assert game.advance(1_000) is None
    opened = game.events[-1]
    assert isinstance(opened, QuestionOpened)
    assert opened.closes_at is None
    assert game.answer("p1", "a", 9_000) is None
    assert game.answer("p2", "a", 9_001) is None
    game.tick(99_000)
    assert (game.state.phase, game.due()) == (Phase.QUESTION_OPEN, None)

    assert game.advance(99_001) is None
    assert game.state.phase is Phase.QUESTION_CLOSED


def test_a_mixed_game_times_only_the_questions(snapshot: GameSnapshot) -> None:
    """The host talks between questions; a timer closes each one.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    game = paced(snapshot, Pacing.MIXED)
    game.start(0)
    assert game.due() is None

    assert game.advance(100) is None
    assert game.due() == 120
    assert game.advance(101) is Refusal.NOT_ALLOWED
    game.tick(120)
    assert (game.state.phase, game.due()) == (Phase.QUESTION_CLOSED, None)

    assert game.advance(500) is None
    assert game.state.phase is Phase.QUESTION_OPEN
