"""Models for games.

While a game is played, everything about it lives in Redis, where the
game API and the game runner can reach it, and it is gone a day later.
The record here is what lasts: whose game it was, when and where, and
once it has ended, how it ended and who won.
"""

import uuid
from typing import ClassVar

from django.conf import settings
from django.db import models

from brainpint_platform.accounts.models import Organisation, Venue
from brainpint_platform.quizzes.models import Quiz


class Game(models.Model):
    """One playing of a quiz.

    The results worker fills in the last four fields when the game ends.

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
        outcome (str): How it ended: "finished", "cancelled", or empty
            while it hasn't, or never will.
        ended_at (datetime | None): When it ended.
        player_count (int | None): How many played; None if it was
            ended early, as that isn't announced.
        top_score (int | None): The winning score; None if nobody
            played or it was ended early.
    """

    class Outcome(models.TextChoices):
        """How a game ended.

        Attributes:
            FINISHED (str): The last question was revealed.
            CANCELLED (str): The host ended it early.
        """

        FINISHED = "finished", "Finished"
        CANCELLED = "cancelled", "Ended early"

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
    outcome = models.CharField(max_length=10, choices=Outcome.choices, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    player_count = models.PositiveIntegerField(null=True, blank=True)
    top_score = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        """Ordering and rules for games.

        Attributes:
            ordering (list[str]): Newest first.
            indexes (list[models.Index]): For the history page, and for
                finding leaderboards old enough to forget.
            constraints (list[models.BaseConstraint]): A game has an
                end time exactly when it has an outcome.
        """

        ordering: ClassVar[list[str]] = ["-created_at"]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["organisation", "-ended_at"], name="games_history"),
        ]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=(
                    models.Q(outcome="", ended_at__isnull=True)
                    | models.Q(outcome__in=["finished", "cancelled"], ended_at__isnull=False)
                ),
                name="games_game_outcome_has_end",
            ),
        ]

    def __str__(self) -> str:
        """Show the game as its title and code.

        Returns:
            str: For example "Friday quiz (BX4TK)".
        """
        return f"{self.title} ({self.code})"


class Standing(models.Model):
    """One player's place in a finished game's final leaderboard.

    Nicknames may be people's real names, so these rows are deleted 90
    days after the game (`results.forget_old_leaderboards`).

    Attributes:
        game (Game): The game.
        rank (int): Their place, from 1. Tied players share it.
        nickname (str): Their nickname.
        score (int): Their number of correct answers.
    """

    game = models.ForeignKey(Game, on_delete=models.CASCADE, related_name="standings")
    rank = models.PositiveIntegerField()
    nickname = models.CharField(max_length=40)
    score = models.PositiveIntegerField()

    class Meta:
        """Ordering and rules for standings.

        Attributes:
            ordering (list[str]): As on the leaderboard: by rank, then
                by name.
            constraints (list[models.BaseConstraint]): Ranks start at 1.
        """

        ordering: ClassVar[list[str]] = ["rank", "nickname"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(condition=models.Q(rank__gte=1), name="games_standing_rank"),
        ]

    def __str__(self) -> str:
        """Show the place, for the admin and for debugging.

        Returns:
            str: For example "1. Zoë (7)".
        """
        return f"{self.rank}. {self.nickname} ({self.score})"
