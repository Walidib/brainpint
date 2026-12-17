"""What routes ask FastAPI for: the game, the time and who is asking.

Tests replace these, the clock above all, without touching the routes.
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis

from brainpint_adapters.redis_game_store import RedisGameStore
from brainpint_adapters.redis_games import redis_games
from game_api.guesses import GuessLimit
from game_api.problems import refused
from game_api.settings import Settings
from game_api.tokens import InvalidTokenError, PlayerIdentity, PlayerTokens
from game_api.turns import Turns
from game_core.rules import Refusal
from game_core.service import GameService

# Reads the "Authorization: Bearer <token>" header. With auto_error off,
# a missing header gets our own answer instead of FastAPI's.
_bearer = HTTPBearer(auto_error=False, description="The player token from /api/join.")


def get_redis(request: Request) -> Redis:
    """Give a route the Redis client opened when the app started.

    Args:
        request (Request): The incoming request, whose app holds the
            client in `app.state.redis`.

    Returns:
        Redis: The app's shared asyncio Redis client.
    """
    redis: Redis = request.app.state.redis
    return redis


def get_settings(request: Request) -> Settings:
    """Give the settings the app was made with.

    Args:
        request (Request): The incoming request.

    Returns:
        Settings: The settings.
    """
    settings: Settings = request.app.state.settings
    return settings


def get_turns(request: Request) -> Turns:
    """Give the locks that make changes to a game take turns.

    Args:
        request (Request): The incoming request.

    Returns:
        Turns: The app's locks.
    """
    turns: Turns = request.app.state.turns
    return turns


def get_now() -> datetime:
    """Read the clock.

    Returns:
        datetime: The time now, in UTC.
    """
    return datetime.now(UTC)


type RedisClient = Annotated[Redis, Depends(get_redis)]
type AppSettings = Annotated[Settings, Depends(get_settings)]
type Now = Annotated[datetime, Depends(get_now)]
type GameTurns = Annotated[Turns, Depends(get_turns)]


def get_store(redis: RedisClient, settings: AppSettings) -> RedisGameStore:
    """Give the store that holds live games.

    Args:
        redis (Redis): The app's Redis client.
        settings (Settings): Has the key prefix.

    Returns:
        RedisGameStore: The store.
    """
    return RedisGameStore(redis, prefix=settings.redis_prefix)


type Store = Annotated[RedisGameStore, Depends(get_store)]


def get_games(redis: RedisClient, settings: AppSettings) -> GameService:
    """Give the service that changes games by the rules.

    Args:
        redis (Redis): The app's Redis client.
        settings (Settings): Has the key prefix.

    Returns:
        GameService: The service. It also sets the game's next alarm,
            for the game runner.
    """
    return redis_games(redis, prefix=settings.redis_prefix)


def get_guesses(redis: RedisClient, settings: AppSettings) -> GuessLimit:
    """Give the limit on guessing codes.

    Args:
        redis (Redis): The app's Redis client.
        settings (Settings): Has the key prefix.

    Returns:
        GuessLimit: The limit.
    """
    return GuessLimit(redis, prefix=settings.redis_prefix)


def get_tokens(settings: AppSettings) -> PlayerTokens:
    """Give what makes and checks player tokens.

    Args:
        settings (Settings): Has the secret.

    Returns:
        PlayerTokens: The maker and checker.
    """
    return PlayerTokens(settings.player_token_secret.get_secret_value())


type Games = Annotated[GameService, Depends(get_games)]
type Guesses = Annotated[GuessLimit, Depends(get_guesses)]
type Tokens = Annotated[PlayerTokens, Depends(get_tokens)]


def get_identity(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)], tokens: Tokens
) -> PlayerIdentity:
    """Work out which player is asking, from their token.

    Args:
        credentials (HTTPAuthorizationCredentials | None): The header,
            or None if there wasn't one.
        tokens (PlayerTokens): Checks the token.

    Returns:
        PlayerIdentity: The player.

    Raises:
        ProblemError: A 401, if the token is missing or no good.
    """
    if credentials is None:
        raise refused(Refusal.UNKNOWN_PLAYER)
    try:
        return tokens.read(credentials.credentials)
    except InvalidTokenError as error:
        raise refused(Refusal.UNKNOWN_PLAYER) from error


type Identity = Annotated[PlayerIdentity, Depends(get_identity)]
