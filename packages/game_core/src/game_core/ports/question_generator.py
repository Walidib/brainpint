"""The question generator: writes draft questions about a topic.

A fake for tests and local use, Amazon Bedrock on AWS. What it writes
is only ever a draft, which a person reviews before anyone plays it.
"""

from dataclasses import dataclass
from typing import Protocol

from game_core.snapshot import QuestionKind


class TopicRefusedError(Exception):
    """The topic isn't one questions will be written about."""


@dataclass(frozen=True, slots=True, kw_only=True)
class DraftQuestion:
    """A question that hasn't been reviewed, so may well be wrong.

    Attributes:
        prompt (str): The question text.
        options (tuple[str, ...]): The possible answers.
        correct_index (int): Which of them is right, from 0.
        kind (QuestionKind): Multiple choice, or true or false.
    """

    prompt: str
    options: tuple[str, ...]
    correct_index: int
    kind: QuestionKind = QuestionKind.MULTIPLE_CHOICE


class QuestionGenerator(Protocol):
    """Writes draft questions."""

    def generate(self, topic: str, count: int) -> tuple[DraftQuestion, ...]:
        """Write questions about a topic.

        Args:
            topic (str): What they should be about.
            count (int): How many to write.

        Returns:
            tuple[DraftQuestion, ...]: The questions; fewer than
                `count` if some weren't good enough to keep.

        Raises:
            TopicRefusedError: If the topic isn't allowed.
        """
