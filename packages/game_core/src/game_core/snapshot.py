"""The game snapshot: the quiz, frozen when the host starts a game.

Django builds it from the host's quiz, with the questions and options
already in their final order. The game core only reads it. Everything
is checked as it is built, so the rules never meet a round with no
questions or a question with no right answer.
"""

from dataclasses import dataclass
from enum import StrEnum

# How long a question may stay open, in seconds. The platform's quiz
# builder applies the same limits.
MIN_SECONDS = 10
MAX_SECONDS = 120

MIN_OPTIONS = 2
MAX_OPTIONS = 4


class SnapshotError(ValueError):
    """The snapshot breaks a rule, so no game can be played from it."""


class QuestionKind(StrEnum):
    """The kinds of question.

    Attributes:
        MULTIPLE_CHOICE (str): Two to four options, one of them right.
        TRUE_FALSE (str): The same, with exactly two options.
    """

    MULTIPLE_CHOICE = "multiple_choice"
    TRUE_FALSE = "true_false"


class Source(StrEnum):
    """Where a question came from.

    Attributes:
        CURATED (str): One of brainpint's own packs.
        HOST (str): Written by a host.
        AI (str): Generated, then reviewed.
    """

    CURATED = "curated"
    HOST = "host"
    AI = "ai"


class Pacing(StrEnum):
    """What moves a game on from one phase to the next.

    Attributes:
        TIMED (str): Timers run everything.
        HOST (str): The host moves every step on; there are no timers.
        MIXED (str): Questions are timed; the host runs the rest.
    """

    TIMED = "timed"
    HOST = "host"
    MIXED = "mixed"


@dataclass(frozen=True, slots=True, kw_only=True)
class Option:
    """One of a question's possible answers.

    Attributes:
        option_id (str): Its ID, unique within the question.
        text (str): What players read or hear.
    """

    option_id: str
    text: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Question:
    """One question, with its options in the order players see them.

    Attributes:
        question_id (str): Its ID, unique within the game.
        prompt (str): The question text.
        options (tuple[Option, ...]): Two to four options.
        correct_option_id (str): The right option's ID. Never shown to
            players while the question is open.
        kind (QuestionKind): Multiple choice, or true or false.
        source (Source): Where the question came from.
        seconds (int | None): Time allowed for this question, or None
            to use the game's own setting.
    """

    question_id: str
    prompt: str
    options: tuple[Option, ...]
    correct_option_id: str
    kind: QuestionKind = QuestionKind.MULTIPLE_CHOICE
    source: Source = Source.CURATED
    seconds: int | None = None

    def __post_init__(self) -> None:
        """Check the options and the time allowed.

        Raises:
            SnapshotError: If the number of options is wrong, two share
                an ID, the right one is missing, or the time is out of
                range.
        """
        option_ids = [option.option_id for option in self.options]
        if not MIN_OPTIONS <= len(option_ids) <= MAX_OPTIONS:
            raise SnapshotError(f"Question {self.question_id} needs 2 to 4 options.")
        if self.kind is QuestionKind.TRUE_FALSE and len(option_ids) != MIN_OPTIONS:
            raise SnapshotError(f"True or false question {self.question_id} needs 2 options.")
        if len(set(option_ids)) != len(option_ids):
            raise SnapshotError(f"Question {self.question_id} has two options with one ID.")
        if self.correct_option_id not in option_ids:
            raise SnapshotError(f"Question {self.question_id} has no right option.")
        if self.seconds is not None and not MIN_SECONDS <= self.seconds <= MAX_SECONDS:
            raise SnapshotError(f"Question {self.question_id} needs 10 to 120 seconds.")


@dataclass(frozen=True, slots=True, kw_only=True)
class Round:
    """A group of questions played one after another.

    Attributes:
        round_id (str): Its ID, unique within the game.
        title (str): What players see, such as "Music".
        category (str): A category slug, or "mixed". Only a label here;
            Django owns the list of categories.
        questions (tuple[Question, ...]): At least one question.
    """

    round_id: str
    title: str
    category: str
    questions: tuple[Question, ...]

    def __post_init__(self) -> None:
        """Check the round has something to ask.

        Raises:
            SnapshotError: If the round has no questions.
        """
        if not self.questions:
            raise SnapshotError(f"Round {self.round_id} has no questions.")


@dataclass(frozen=True, slots=True, kw_only=True)
class GameSettings:
    """How the game is run.

    Attributes:
        seconds_per_question (int): Time allowed for a question that
            doesn't set its own.
        max_players (int): The most players who may join, from the
            host's plan.
        pacing (Pacing): What moves the game on.
        round_intro_seconds (int): How long a round's title shows.
        reveal_seconds (int): How long the right answer shows.
        leaderboard_seconds (int): How long the leaderboard then shows
            at the end of a round. The last round goes straight to the
            final results.
    """

    seconds_per_question: int
    max_players: int
    pacing: Pacing = Pacing.TIMED
    round_intro_seconds: int = 5
    reveal_seconds: int = 8
    leaderboard_seconds: int = 8

    def __post_init__(self) -> None:
        """Check every number is in range.

        Raises:
            SnapshotError: If the time per question is out of range, or
                another number is less than 1.
        """
        if not MIN_SECONDS <= self.seconds_per_question <= MAX_SECONDS:
            raise SnapshotError("A game needs 10 to 120 seconds per question.")
        others = (
            self.max_players,
            self.round_intro_seconds,
            self.reveal_seconds,
            self.leaderboard_seconds,
        )
        if min(others) < 1:
            raise SnapshotError("The player limit and every other time must be at least 1.")


@dataclass(frozen=True, slots=True, kw_only=True)
class GameSnapshot:
    """Everything about a game that is fixed before it starts.

    Attributes:
        game_id (str): The game's ID.
        code (str): The short code players type to join.
        rounds (tuple[Round, ...]): At least one round, in order.
        settings (GameSettings): How the game is run.
        league_id (str | None): The league the game counts towards, if
            any. The core only passes it on.
    """

    game_id: str
    code: str
    rounds: tuple[Round, ...]
    settings: GameSettings
    league_id: str | None = None

    def __post_init__(self) -> None:
        """Check the rounds, and that no ID is used twice.

        Answers and results name a question by its ID alone, so a
        question can't appear twice, even in different rounds.

        Raises:
            SnapshotError: If there are no rounds, or a round or
                question ID is repeated.
        """
        if not self.rounds:
            raise SnapshotError("A game needs at least one round.")
        round_ids = [round_.round_id for round_ in self.rounds]
        if len(set(round_ids)) != len(round_ids):
            raise SnapshotError("Two rounds have the same ID.")
        question_ids = [
            question.question_id for round_ in self.rounds for question in round_.questions
        ]
        if len(set(question_ids)) != len(question_ids):
            raise SnapshotError("Two questions have the same ID.")
