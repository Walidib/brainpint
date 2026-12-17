"""The rules that must always hold, checked on random games.

There is one test for each rule in "Rules that must always hold" in
docs/game-core.md, in the same order. Where a rule needs a deadline or
a score, the test works it out again from the design, so a mistake in
the game core can't hide by being made twice.
"""

from collections import Counter
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta

from game_driver import Driver
from game_strategies import History, histories
from hypothesis import given, settings
from hypothesis import strategies as st

from game_core.inputs import SubmitAnswer, Tick
from game_core.nicknames import clean_nickname
from game_core.rules import Accepted, Refusal, Rejected, apply
from game_core.scoring import leaderboard
from game_core.snapshot import Pacing
from game_core.state import GameState, Phase, Player
from game_core.timing import answer_deadline, next_deadline
from game_core.views import big_screen_view, player_view

OVER = {Phase.FINISHED, Phase.CANCELLED}

# The time an example takes depends on the machine, not on the rules.
# The default limit of 200 ms would fail a slow CI run for no reason.
on_random_games = settings(deadline=None)


def own_deadline(state: GameState, player: Player, *, extra: bool = True) -> datetime | None:
    """Work out a player's deadline from the design's formula.

    Args:
        state (GameState): A game with a question open.
        player (Player): The player.
        extra (bool): Whether to count their extra time.

    Returns:
        datetime | None: The deadline, or None in host pacing.
    """
    if state.snapshot.settings.pacing is Pacing.HOST:
        return None
    assert state.phase_started_at is not None
    seconds = state.current_question.seconds or state.snapshot.settings.seconds_per_question
    allowance = player.time_allowance if extra else 0
    return state.phase_started_at + timedelta(seconds=seconds * (1 + allowance / 100))


def points(state: GameState) -> dict[str, int]:
    """Read each player's score from the leaderboard.

    Args:
        state (GameState): The game.

    Returns:
        dict[str, int]: The scores, by player ID.
    """
    return {row.player_id: row.score for row in leaderboard(state)}


def test_random_games_get_somewhere() -> None:
    """Otherwise the tests below could pass without testing much.

    Of 300 random games, some must finish, some must be cancelled, and
    in some a player must get two questions right.
    """
    seen: Counter[str] = Counter()

    @settings(deadline=None, max_examples=300, database=None)
    @given(histories())
    def count(history: History) -> None:
        """Note what happened in a game.

        Args:
            history (History): A random game.
        """
        end = history.states[-1]
        seen[end.phase] += 1
        seen["scored twice"] += max(points(end).values(), default=0) >= 2

    count()

    assert seen[Phase.FINISHED] >= 10
    assert seen[Phase.CANCELLED] >= 5
    assert seen["scored twice"] >= 3


@on_random_games
@given(histories())
def test_1_scores_never_go_down(history: History) -> None:
    """Whatever happens, nobody loses a point.

    Args:
        history (History): A random game.
    """
    for step in history.steps:
        after = points(step.after)
        for player_id, score in points(step.before).items():
            assert after[player_id] >= score


# More games than the rest: few answers land just after a deadline.
@settings(on_random_games, max_examples=300)
@given(histories())
def test_2_only_answers_in_time_score(history: History) -> None:
    """Late answers are refused, and scores match those in time.

    The test keeps its own note of each player's last answer in time,
    marks it, and expects the leaderboard to agree.

    Args:
        history (History): A random game.
    """
    in_time: dict[tuple[str, str], bool] = {}
    for step in history.steps:
        answer, before = step.game_input, step.before
        if not isinstance(answer, SubmitAnswer):
            continue
        player = before.player(answer.player_id)
        if before.phase is not Phase.QUESTION_OPEN or player is None:
            assert isinstance(step.outcome, Rejected)
            continue
        limits = [own_deadline(before, player), next_deadline(before)]
        if any(limit is not None and answer.at > limit for limit in limits):
            assert isinstance(step.outcome, Rejected)
        elif isinstance(step.outcome, Accepted):
            right = answer.option_id == before.current_question.correct_option_id
            in_time[player.player_id, answer.question_id] = right

    end = history.states[-1]
    closed = {result.question_id for result in end.results}
    expected = Counter(
        player_id
        for (player_id, question_id), right in in_time.items()
        if right and question_id in closed
    )
    assert points(end) == {player.player_id: expected[player.player_id] for player in end.players}


@on_random_games
@given(histories())
def test_3_results_never_change(history: History) -> None:
    """A closed question's results stay; new ones go after them.

    Args:
        history (History): A random game.
    """
    for step in history.steps:
        earlier = step.before.results
        assert step.after.results[: len(earlier)] == earlier


@on_random_games
@given(histories())
def test_4_the_leaderboard_has_everyone_once(history: History) -> None:
    """Nobody is left out, and nobody is listed twice.

    Args:
        history (History): A random game.
    """
    for state in history.states:
        listed = sorted(row.player_id for row in leaderboard(state))
        assert listed == sorted(player.player_id for player in state.players)


@on_random_games
@given(histories())
def test_5_no_score_beats_the_questions_played(history: History) -> None:
    """Only questions closed since a player joined can earn points.

    Args:
        history (History): A random game.
    """
    closed_at_joining: dict[str, int] = {}
    for state in history.states:
        for player_id, score in points(state).items():
            missed = closed_at_joining.setdefault(player_id, len(state.results))
            assert score <= len(state.results) - missed


@on_random_games
@given(histories())
def test_6_a_game_that_is_over_stays_over(history: History) -> None:
    """Everything is refused but a tick, which changes nothing.

    Args:
        history (History): A random game.
    """
    for step in history.steps:
        if step.before.phase in OVER:
            if isinstance(step.game_input, Tick):
                assert step.outcome == Accepted(step.before, ())
            else:
                assert step.outcome == Rejected(Refusal.GAME_OVER)


@on_random_games
@given(histories())
def test_7_the_version_counts_changes(history: History) -> None:
    """It goes up by one with a change, and is the events' number.

    Args:
        history (History): A random game.
    """
    for step in history.steps:
        if isinstance(step.outcome, Rejected):
            continue
        if replace(step.after, version=0) == replace(step.before, version=0):
            assert step.outcome == Accepted(step.before, ())
        else:
            assert step.after.version == step.before.version + 1
            assert step.outcome.events
            assert {event.seq for event in step.outcome.events} == {step.after.version}


@on_random_games
@given(histories())
def test_8_a_tick_acts_on_the_deadline_and_not_before(history: History) -> None:
    """An early tick changes nothing; one that is due always does.

    Args:
        history (History): A random game.
    """
    for step in history.steps:
        if isinstance(step.game_input, Tick):
            due = next_deadline(step.before)
            if due is None or step.game_input.at < due:
                assert step.outcome == Accepted(step.before, ())
            else:
                assert step.after.phase is not step.before.phase


@on_random_games
@given(histories())
def test_9_extra_time_never_shortens_anyones_time(history: History) -> None:
    """Until you answer, you have all your time.

    After that you can change your answer until at least the base
    deadline, as long as someone else is still to answer.

    Args:
        history (History): A random game.
    """
    for state in history.states:
        if state.phase is not Phase.QUESTION_OPEN:
            continue
        for player in state.players:
            actual = answer_deadline(state, player)
            if state.answer_from(player.player_id) is None:
                assert actual == own_deadline(state, player)
            elif len(state.answers) < len(state.players):
                base = own_deadline(state, player, extra=False)
                assert actual == base or (actual and base and actual > base)


@on_random_games
@given(histories())
def test_10_no_view_gives_the_answer_away(history: History) -> None:
    """Changing which option is right changes nothing anyone can see.

    This is stronger than checking one field is empty: it would catch
    the answer leaking through any field, now or later.

    Args:
        history (History): A random game.
    """
    for state in history.states:
        if state.phase is not Phase.QUESTION_OPEN:
            continue
        for option in state.current_question.options:
            twin = with_right_option(state, option.option_id)
            assert big_screen_view(twin) == big_screen_view(state)
            for player in state.players:
                assert player_view(twin, player.player_id) == player_view(state, player.player_id)


def with_right_option(state: GameState, option_id: str) -> GameState:
    """Copy a game, making another option the right one.

    Args:
        state (GameState): The game.
        option_id (str): The option to make right, in the current
            question.

    Returns:
        GameState: The same game but for that.
    """
    current = state.current_question
    changed = replace(current, correct_option_id=option_id)
    rounds = tuple(
        replace(
            round_,
            questions=tuple(changed if each is current else each for each in round_.questions),
        )
        for round_ in state.snapshot.rounds
    )
    return replace(state, snapshot=replace(state.snapshot, rounds=rounds))


@on_random_games
@given(histories())
def test_11_the_same_inputs_play_out_the_same_way(history: History) -> None:
    """Play the inputs again on a copy of the quiz, and compare.

    Args:
        history (History): A random game.
    """
    state = deepcopy(history.start)
    for step in history.steps:
        outcome = apply(state, deepcopy(step.game_input))
        assert outcome == step.outcome
        state = outcome.state if isinstance(outcome, Accepted) else state


# Characters that can't be seen on their own: spaces, joiners, a text
# direction override, an accent with no letter, and "blank" symbols.
UNSEEN = " \u3000\u200b\u200c\u200d\u202e\u0308\ufe0f\u115f\u1160\u2800\u3164\uffa0"


@settings(on_random_games, max_examples=50)
@given(histories())
def test_a_stored_game_plays_out_the_same_way(history: History) -> None:
    """Through the service and adapters, nothing is lost or added.

    Args:
        history (History): A random game, played with `apply()` alone.
    """
    game = Driver(history.start.snapshot)
    for step in history.steps:
        refusal = game.send(step.game_input)
        assert refusal == getattr(step.outcome, "reason", None)
    assert game.state == history.states[-1]
    assert game.events == [
        event
        for step in history.steps
        if isinstance(step.outcome, Accepted)
        for event in step.outcome.events
    ]


@settings(deadline=None, max_examples=500)
@given(st.text(st.sampled_from("aS\u00e9" + UNSEEN), max_size=25))
def test_an_accepted_nickname_can_be_seen(text: str) -> None:
    """It has something to show, and cleaning it again does nothing.

    Args:
        text (str): What a player typed.
    """
    nickname = clean_nickname(text)
    if nickname is not None:
        assert nickname.strip(UNSEEN)
        assert len(nickname) <= 20
        assert clean_nickname(nickname) == nickname
