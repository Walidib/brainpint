"""Opening a game: freezing a quiz, and giving it a code.

The quiz is copied into a snapshot that never changes, so a host can
edit the quiz the moment its game is open.
"""

import secrets
import uuid
from collections import Counter

from django.db import transaction
from django.utils import timezone

from brainpint_platform.accounts.models import User, Venue
from brainpint_platform.games import live
from brainpint_platform.games.models import Game
from brainpint_platform.questions.models import Question
from brainpint_platform.quizzes.models import Quiz, Round
from game_core import snapshot as core
from game_core.ports import CodeTakenError

# How many may play on the free tier. Every game has this limit until
# there are plans (BP-080).
FREE_TIER_PLAYERS = 10

# Codes are read off a screen across a pub and typed on a phone. So
# there are no characters that look alike (0 and O, 1, I and L, 2 and
# Z, 5 and S, 6 and G, 8 and B), and no vowels, so few make a word.
CODE_ALPHABET = "CDFHJKMNPQRTVWXY3479"
CODE_LENGTH = 5

# With over three million codes, even a second try is rare.
_CODE_TRIES = 10


class QuizNotReadyError(Exception):
    """The quiz can't be played as it is.

    Attributes:
        problems (list[str]): What the host needs to fix.
    """

    def __init__(self, problems: list[str]) -> None:
        """Keep the list of problems.

        Args:
            problems (list[str]): One sentence for each.
        """
        super().__init__(" ".join(problems))
        self.problems = problems


def _rounds(quiz: Quiz) -> list[Round]:
    """Read everything a game needs from a quiz, in four queries.

    Args:
        quiz (Quiz): The quiz.

    Returns:
        list[Round]: Its rounds, in order, with their questions and
            options.
    """
    return list(
        quiz.rounds.select_related("category").prefetch_related(
            "round_questions__question__options"
        )
    )


def _questions(round_: Round) -> list[Question]:
    """List a round's questions in playing order.

    Args:
        round_ (Round): A round from `_rounds()`.

    Returns:
        list[Question]: The questions.
    """
    return [entry.question for entry in round_.round_questions.all()]


def _problems(rounds: list[Round]) -> list[str]:
    """List what stops some rounds being played.

    Args:
        rounds (list[Round]): The rounds, from `_rounds()`.

    Returns:
        list[str]: One sentence for each problem, in playing order;
            empty when the quiz is ready.
    """
    found = [
        f"Round {round_.position} ({round_.display_title}) has no questions. "
        "Add some, or remove the round."
        for round_ in rounds
        if not _questions(round_)
    ]
    questions = [question for round_ in rounds for question in _questions(round_)]
    # A question is published when it is picked, but may not stay so.
    found += [
        f"“{question}” is no longer published. Replace it."
        for question in dict.fromkeys(questions)
        if question.status != Question.Status.PUBLISHED
    ]
    found += [
        f"“{question}” is in more than one round. Keep it in one."
        for question, times in Counter(questions).items()
        if times > 1
    ]
    return found


def problems(quiz: Quiz) -> list[str]:
    """List what stops a quiz being played.

    Args:
        quiz (Quiz): The quiz.

    Returns:
        list[str]: One sentence for each problem; empty when a game can
            be opened.
    """
    return _problems(_rounds(quiz))


def _freeze_question(question: Question) -> core.Question:
    """Copy a question for a game.

    Args:
        question (Question): A published question, with its options.

    Returns:
        core.Question: The copy. Its options are known by their
            position, which says nothing about which is right.
    """
    options = list(question.options.all())
    return core.Question(
        question_id=str(question.pk),
        prompt=question.prompt,
        options=tuple(
            core.Option(option_id=str(option.position), text=option.text) for option in options
        ),
        correct_option_id=next(str(each.position) for each in options if each.is_correct),
        kind=core.QuestionKind(question.kind),
        source=core.Source(question.source),
        seconds=question.seconds,
    )


def _freeze(quiz: Quiz, rounds: list[Round], game_id: str, code: str) -> core.GameSnapshot:
    """Copy a whole quiz for a game.

    Args:
        quiz (Quiz): The quiz.
        rounds (list[Round]): Its rounds, which have no problems.
        game_id (str): The new game's ID.
        code (str): The new game's code.

    Returns:
        core.GameSnapshot: A timed game, with the free tier's limit.
    """
    return core.GameSnapshot(
        game_id=game_id,
        code=code,
        rounds=tuple(
            core.Round(
                round_id=str(round_.pk),
                title=round_.display_title,
                category=round_.category.slug if round_.category else "mixed",
                questions=tuple(_freeze_question(each) for each in _questions(round_)),
            )
            for round_ in rounds
        ),
        settings=core.GameSettings(
            seconds_per_question=quiz.seconds_per_question, max_players=FREE_TIER_PLAYERS
        ),
    )


def new_code() -> str:
    """Make up a code for players to type.

    Returns:
        str: Five characters, for example "X4TKM".
    """
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def open_game(quiz: Quiz, *, host: User, venue: Venue | None = None) -> Game:
    """Open a game's lobby, so players can join.

    The record is saved only if the game reaches Redis: if it doesn't,
    the error undoes it. The other way round, a game left in Redis
    without a record does no harm, and expires within a day.

    Args:
        quiz (Quiz): The quiz to play.
        host (User): Who is opening the game.
        venue (Venue | None): Where it is played, if anywhere special.
            The caller checks that it is the organisation's own.

    Returns:
        Game: The new game.

    Raises:
        QuizNotReadyError: If the quiz has something to fix first.
        CodeTakenError: If every code tried was in use.
        RedisError: If Redis can't be reached.
    """
    rounds = _rounds(quiz)
    if found := _problems(rounds):
        raise QuizNotReadyError(found)
    game_id = uuid.uuid4()
    tries = 0
    while True:
        tries += 1
        code = new_code()
        try:
            with transaction.atomic():
                game = Game.objects.create(
                    id=game_id,
                    organisation=quiz.organisation,
                    quiz=quiz,
                    title=quiz.title,
                    venue=venue,
                    code=code,
                    created_by=host,
                )
                live.create(_freeze(quiz, rounds, str(game_id), code), timezone.now())
            return game
        except CodeTakenError:
            if tries == _CODE_TRIES:
                raise
