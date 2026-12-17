"""The game API application factory.

Run it locally with:
    uv run uvicorn game_api.main:create_app --factory --reload
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis

from game_api import health, page, play
from game_api.problems import add_problem_handlers
from game_api.settings import Settings
from game_api.turns import Turns


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the game API, with a Redis client open for its lifetime.

    Args:
        settings (Settings | None): The settings to use. When None,
            they are read from environment variables.

    Returns:
        FastAPI: The app, ready for uvicorn or a test client.
    """
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Open the Redis client at start-up and close it at shutdown.

        Args:
            app (FastAPI): The app starting up; the client is stored
                in `app.state.redis`.

        Yields:
            None: Control returns to FastAPI while the app serves
                requests.
        """
        redis = Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=settings.redis_timeout_seconds,
            socket_timeout=settings.redis_timeout_seconds,
        )
        app.state.redis = redis
        try:
            yield
        finally:
            await redis.aclose()

    app = FastAPI(title="brainpint game API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.turns = Turns()
    add_problem_handlers(app)
    app.include_router(health.router)
    app.include_router(play.router)
    app.include_router(page.router)
    app.mount("/assets", page.Assets(settings.player_page))
    return app
