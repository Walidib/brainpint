"""A game's two sides for the game API's tests: phones, and the rest."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from typing import Any

from game_strategies import playable_snapshot
from httpx import ASGITransport, AsyncClient, Response
from redis.asyncio import Redis

from brainpint_adapters.codec import decode_event
from brainpint_adapters.redis_event_bus import RedisEventBus
from brainpint_adapters.redis_game_store import RedisGameStore
from game_api.dependencies import NoAlarms, get_now
from game_api.main import create_app
from game_api.settings import Settings
from game_core.events import GameEvent
from game_core.inputs import GameInput, StartGame
from game_core.memory import FakeClock, NoBroadcaster
from game_core.rules import Accepted
from game_core.service import GameService
from game_core.state import GameState


@asynccontextmanager
async def another_copy(settings: Settings, clock: FakeClock) -> AsyncIterator[AsyncClient]:
    """Run one more copy of the app, as after a restart or a scale-up.

    Args:
        settings (Settings): The same settings as the first copy.
        clock (FakeClock): The test's clock.

    Yields:
        AsyncClient: A connection to the new copy.
    """
    app = create_app(settings)
    app.dependency_overrides[get_now] = clock.now
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://test") as client,
    ):
        yield client


class Phone:
    """One player's phone, which remembers its token.

    Attributes:
        joined (Response): The answer to joining.
        token (str): Its token; empty if it couldn't join.
    """

    def __init__(self, client: AsyncClient, joined: Response) -> None:
        """Keep the token from joining.

        Args:
            client (AsyncClient): The connection.
            joined (Response): The answer to joining.
        """
        self._client = client
        self.joined = joined
        self.token = joined.json().get("token", "")

    @property
    def headers(self) -> dict[str, str]:
        """Show who is asking.

        Returns:
            dict[str, str]: The header with the token.
        """
        return {"Authorization": f"Bearer {self.token}"}

    async def state(self) -> Response:
        """Ask what to show.

        Returns:
            Response: The answer.
        """
        return await self._client.get("/api/state", headers=self.headers)

    async def view(self) -> dict[str, Any]:
        """Look at the game.

        Returns:
            dict[str, Any]: What the phone may show.
        """
        response = await self.state()
        assert response.status_code == 200, response.text
        view: dict[str, Any] = response.json()["view"]
        return view

    async def answer(self, option_id: str, question_id: str = "q1") -> Response:
        """Choose an option.

        Args:
            option_id (str): The option.
            question_id (str): The question; the first by default.

        Returns:
            Response: The answer.
        """
        chosen = {"question_id": question_id, "option_id": option_id}
        return await self._client.put("/api/answer", json=chosen, headers=self.headers)


class Stage:
    """Everything about a game that isn't a player's phone.

    Attributes:
        clock (FakeClock): The time, for the app and the game.
        game_id (str): The game's ID.
        code (str): The game's code.
    """

    def __init__(self, client: AsyncClient, redis: Redis, prefix: str, clock: FakeClock) -> None:
        """Set up beside the app, on the same Redis.

        Args:
            client (AsyncClient): The phones' connection.
            redis (Redis): The app's Redis client.
            prefix (str): The test's own key prefix.
            clock (FakeClock): The test's clock.
        """
        self.clock = clock
        self.game_id = "game-1"
        self.code = "BX4TK"
        self._client = client
        self._redis = redis
        self._store = RedisGameStore(redis, prefix=prefix)
        self._bus = RedisEventBus(redis, prefix=prefix)
        self._games = GameService(
            store=self._store, bus=self._bus, runner=NoAlarms(), broadcaster=NoBroadcaster()
        )

    async def open(self, max_players: int = 4) -> None:
        """Open a lobby: two questions, then a round of one.

        Args:
            max_players (int): The most who may join.
        """
        snapshot = playable_snapshot()
        settings = replace(snapshot.settings, max_players=max_players)
        snapshot = replace(snapshot, code=self.code, settings=settings)
        await self._games.create(snapshot, self.clock.now())

    async def join(self, nickname: Any, **more: Any) -> Phone:
        """Join the game from a new phone.

        Args:
            nickname (Any): What the player types.
            **more (Any): Other fields to send, or to send instead.

        Returns:
            Phone: The phone, whether or not it got in.
        """
        wanted = {"code": self.code, "nickname": nickname, **more}
        return Phone(self._client, await self._client.post("/api/join", json=wanted))

    async def do(self, game_input: GameInput) -> None:
        """Give the game an input, as the host would.

        Args:
            game_input (GameInput): The input, which must be accepted.
        """
        assert isinstance(await self._games.apply(self.game_id, game_input), Accepted)

    async def wait(self, seconds: float) -> None:
        """Move the clock, then wake the game, as the runner would.

        Args:
            seconds (float): How long to wait.
        """
        self.clock.move_to(self.clock.now() + timedelta(seconds=seconds))
        await self._games.wake(self.game_id, self.clock.now())

    async def ask_first_question(self) -> None:
        """Start the game and wait out the first round's intro."""
        await self.do(StartGame(at=self.clock.now()))
        await self.wait(playable_snapshot().settings.round_intro_seconds)

    async def game(self) -> GameState:
        """Look at the stored game.

        Returns:
            GameState: The game.
        """
        state = await self._store.load(self.game_id)
        assert state is not None
        return state

    async def events(self) -> list[GameEvent]:
        """Read every event so far.

        Returns:
            list[GameEvent]: The events, in order.
        """
        entries: list[Any] = await self._redis.xrange(self._bus.stream)  # type: ignore[assignment]
        return [decode_event(fields[b"event"]) for _, fields in entries]
