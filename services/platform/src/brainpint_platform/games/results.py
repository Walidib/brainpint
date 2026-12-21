"""Saving how games ended, and forgetting who played, in time.

The results worker calls `record()` with each event it reads. Events
can arrive more than once, so saving the same one twice changes
nothing.
"""

import logging
import uuid
from datetime import datetime, timedelta

from django.db import transaction

from brainpint_platform.games.models import Game, Standing
from game_core.events import GameCancelled, GameEvent, GameFinished

logger = logging.getLogger(__name__)

# How long a finished game's leaderboard, with its nicknames, is kept.
KEEP_LEADERBOARD = timedelta(days=90)


def record(event: GameEvent) -> bool:
    """Save how a game ended, if the event says it has.

    Args:
        event (GameEvent): Any event from the stream.

    Returns:
        bool: True if something was saved; False for any other event,
            one already saved, or a game Django doesn't know.
    """
    if not isinstance(event, GameFinished | GameCancelled):
        return False
    try:
        game_id = uuid.UUID(event.game_id)
    except ValueError:
        logger.warning("An event names a game that isn't one of ours")
        return False
    with transaction.atomic():
        # Locked, so two workers can't both save the same game.
        game = Game.objects.select_for_update().filter(pk=game_id).first()
        if game is None:
            logger.warning("Game %s isn't in the database", game_id)
            return False
        if game.outcome:
            return False
        game.ended_at = event.at
        if isinstance(event, GameCancelled):
            game.outcome = Game.Outcome.CANCELLED
        else:
            game.outcome = Game.Outcome.FINISHED
            game.player_count = len(event.standings)
            game.top_score = max((row.score for row in event.standings), default=None)
            Standing.objects.bulk_create(
                Standing(game=game, rank=row.rank, nickname=row.nickname, score=row.score)
                for row in event.standings
            )
        game.save(update_fields=["outcome", "ended_at", "player_count", "top_score"])
    return True


def forget_old_leaderboards(now: datetime) -> int:
    """Delete leaderboards from games that ended long enough ago.

    The game's record stays, with its number of players and top score.

    Args:
        now (datetime): The time now.

    Returns:
        int: How many rows were deleted.
    """
    deleted, _ = Standing.objects.filter(game__ended_at__lt=now - KEEP_LEADERBOARD).delete()
    return deleted


def is_forgotten(game: Game, now: datetime) -> bool:
    """Say whether a game's leaderboard is old enough to be deleted.

    Args:
        game (Game): The game.
        now (datetime): The time now.

    Returns:
        bool: True for a finished game that ended over 90 days ago.
    """
    return game.ended_at is not None and game.ended_at < now - KEEP_LEADERBOARD
