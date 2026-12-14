"""Checking answers, counting scores and ranking players.

One point for each correct answer. Speed never matters.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from game_core.nicknames import nickname_key
from game_core.snapshot import Question
from game_core.state import GameState, PlayerResult, QuestionResult


@dataclass(frozen=True, slots=True, kw_only=True)
class OptionCount:
    """How many players chose an option.

    Attributes:
        option_id (str): The option.
        count (int): The number of players.
    """

    option_id: str
    count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class LeaderboardRow:
    """One player's place on the leaderboard.

    Attributes:
        player_id (str): The player.
        nickname (str): Their nickname.
        score (int): Their number of correct answers.
        rank (int): Their place, from 1. Tied players share it.
    """

    player_id: str
    nickname: str
    score: int
    rank: int


def mark(state: GameState) -> QuestionResult:
    """Mark everyone's answer to the current question.

    Args:
        state (GameState): The game, with the question still open.

    Returns:
        QuestionResult: One result for each player, including those
            who didn't answer.
    """
    question = state.current_question
    chosen = {answer.player_id: answer.option_id for answer in state.answers}
    return QuestionResult(
        question_id=question.question_id,
        player_results=tuple(
            PlayerResult(
                player_id=player.player_id,
                option_id=chosen.get(player.player_id),
                correct=chosen.get(player.player_id) == question.correct_option_id,
            )
            for player in state.players
        ),
    )


def option_counts(question: Question, result: QuestionResult) -> tuple[OptionCount, ...]:
    """Count how many players chose each option.

    Args:
        question (Question): The question.
        result (QuestionResult): Its results.

    Returns:
        tuple[OptionCount, ...]: One count for each option, in display
            order, with 0 for an option nobody chose.
    """
    counts = Counter(player_result.option_id for player_result in result.player_results)
    return tuple(
        OptionCount(option_id=option.option_id, count=counts[option.option_id])
        for option in question.options
    )


def scores(results: Iterable[QuestionResult]) -> Counter[str]:
    """Add up every player's correct answers.

    Args:
        results (Iterable[QuestionResult]): The closed questions.

    Returns:
        Counter[str]: Each player's score, by player ID; 0 for a player
            with no correct answers.
    """
    return Counter(
        player_result.player_id
        for result in results
        for player_result in result.player_results
        if player_result.correct
    )


def leaderboard(state: GameState) -> tuple[LeaderboardRow, ...]:
    """Rank every player by score.

    Tied players share a rank, and the next rank is skipped: 1, 1, 3.
    They are listed by nickname, ignoring case.

    Args:
        state (GameState): The game.

    Returns:
        tuple[LeaderboardRow, ...]: Every player once, best first.
    """
    score = scores(state.results)
    ordered = sorted(
        state.players,
        key=lambda player: (-score[player.player_id], nickname_key(player.nickname)),
    )
    ranking = [score[player.player_id] for player in ordered]
    return tuple(
        LeaderboardRow(
            player_id=player.player_id,
            nickname=player.nickname,
            score=points,
            # The first place with this score is the rank they share.
            rank=ranking.index(points) + 1,
        )
        for player, points in zip(ordered, ranking, strict=True)
    )
