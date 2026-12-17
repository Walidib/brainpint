"""A question generator that only knows how to add up."""

from collections.abc import Collection

from game_core.ports.question_generator import DraftQuestion, TopicRefusedError


class FakeQuestionGenerator:
    """Writes the same sums every time, whatever the topic."""

    def __init__(self, refused: Collection[str] = ()) -> None:
        """Choose which topics to refuse.

        Args:
            refused (Collection[str]): Topics that will be refused, to
                test what happens then.
        """
        self._refused = refused

    def generate(self, topic: str, count: int) -> tuple[DraftQuestion, ...]:
        """Write questions that mention the topic.

        Args:
            topic (str): What they should be about.
            count (int): How many to write.

        Returns:
            tuple[DraftQuestion, ...]: Exactly `count` questions, with
                the right answer in a different place each time.

        Raises:
            TopicRefusedError: If the topic was one to refuse.
        """
        if topic in self._refused:
            raise TopicRefusedError(topic)
        return tuple(_sum(topic, number) for number in range(1, count + 1))


def _sum(topic: str, number: int) -> DraftQuestion:
    """Write one sum, with four different answers.

    Args:
        topic (str): The topic to mention.
        number (int): Which question this is, from 1.

    Returns:
        DraftQuestion: "What is `number` + 10?"
    """
    correct_index = number % 4
    first = number + 10 - correct_index
    return DraftQuestion(
        prompt=f"{topic}: what is {number} + 10?",
        options=tuple(str(first + step) for step in range(4)),
        correct_index=correct_index,
    )
