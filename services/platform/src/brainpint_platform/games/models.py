"""Models for games.

While a game is played, everything about it lives in Redis, where the
game API and the game runner can reach it, and it is gone a day later.
The record here is what lasts: whose game it was, when and where.
"""

import uuid
from typing import ClassVar

from django.conf import settings
from django.db import models

from brainpint_platform.accounts.models import Organisation, Venue
from brainpint_platform.quizzes.models import Quiz


class Game(models.Model):
    """One playing of a quiz.

    Attributes:
        id (UUID): The game's ID everywhere, including in Redis and in
            events. It is random, so it can't be guessed.
        organisation (Organisation): Whose game it is; only its hosts
            can see it. Deleting the organisation deletes its games.
        quiz (Quiz | None): The quiz it was made from, or None once
            that quiz is deleted.
        title (str): The quiz's title at the time, kept in case the
            quiz is renamed or deleted.
        venue (Venue | None): Where it was played; None for a game
            between friends, or once the venue is deleted.
        code (str): What players type to join. A code can be used
            again once its game has gone from Redis, so it doesn't
            identify a game here.
        created_by (User | None): The host who opened it, kept for the
            record.
        created_at (datetime): When its lobby opened.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(Organisation, on_delete=models.CASCADE, related_name="games")
    quiz = models.ForeignKey(
        Quiz, on_delete=models.SET_NULL, null=True, blank=True, related_name="games"
    )
    title = models.CharField(max_length=100)
    venue = models.ForeignKey(
        Venue, on_delete=models.SET_NULL, null=True, blank=True, related_name="games"
    )
    code = models.CharField(max_length=10)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="games_opened",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Ordering for games.

        Attributes:
            ordering (list[str]): Newest first.
        """

        ordering: ClassVar[list[str]] = ["-created_at"]

    def __str__(self) -> str:
        """Show the game as its title and code.

        Returns:
            str: For example "Friday quiz (BX4TK)".
        """
        return f"{self.title} ({self.code})"
