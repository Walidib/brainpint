"""Playing a stored game: the rules joined to the ports.

Whoever has an input for a game, be it the game API, the game runner or
a Lambda, gives it to `GameService`. Loading, saving, announcing and
setting the next alarm are then done the same way every time.
"""

import asyncio
import random
from datetime import datetime

from game_core.events import GameCreated
from game_core.inputs import GameInput, Tick
from game_core.ports import Broadcaster, EventBus, GameRunner, GameStore, StaleGameError
from game_core.rules import Outcome, Rejected, apply
from game_core.snapshot import GameSnapshot
from game_core.state import GameState
from game_core.timing import next_deadline

# How often to try again when other players' answers get in first. Each
# failure means somebody else's answer was saved, so a full room of
# phones sorts itself out in far fewer goes than this.
MAX_ATTEMPTS = 50

# The longest wait before trying again. Each wait is a random part of
# it. Without one, two servers can fall into step, and the same one
# loses every time.
LONGEST_PAUSE_SECONDS = 0.02


class GameNotFoundError(Exception):
    """There is no such game, or it ended long enough ago to be gone."""


async def create_game(
    snapshot: GameSnapshot, at: datetime, *, store: GameStore, bus: EventBus
) -> GameState:
    """Open a new game's lobby.

    Nothing is timed or on screen yet, so this needs only two of the
    ports. Django creates games with it.

    Args:
        snapshot (GameSnapshot): The quiz and its settings.
        at (datetime): The time now.
        store (GameStore): Where games are kept.
        bus (EventBus): Where events are published.

    Returns:
        GameState: The new game.

    Raises:
        CodeTakenError: If another game has the code. Try another.
    """
    state = GameState(snapshot=snapshot)
    await store.create(state)
    created = GameCreated(game_id=snapshot.game_id, seq=state.version, at=at, snapshot=snapshot)
    await bus.publish((created,))
    return state


class GameService:
    """Applies inputs to stored games."""

    def __init__(
        self, *, store: GameStore, bus: EventBus, runner: GameRunner, broadcaster: Broadcaster
    ) -> None:
        """Choose the adapters to use.

        Args:
            store (GameStore): Where games are kept.
            bus (EventBus): Where events are published.
            runner (GameRunner): What wakes games up.
            broadcaster (Broadcaster): What tells screens to look again.
        """
        self._store = store
        self._bus = bus
        self._runner = runner
        self._broadcaster = broadcaster

    async def create(self, snapshot: GameSnapshot, at: datetime) -> GameState:
        """Open a new game's lobby.

        Args:
            snapshot (GameSnapshot): The quiz and its settings.
            at (datetime): The time now.

        Returns:
            GameState: The new game.

        Raises:
            CodeTakenError: If another game has the code. Try another.
        """
        return await create_game(snapshot, at, store=self._store, bus=self._bus)

    async def apply(self, game_id: str, game_input: GameInput) -> Outcome:
        """Apply an input to a stored game.

        If someone else changes the game in the meantime, the input is
        applied again to the game as it is now, which may mean a
        different answer: there might be no room left, for example.

        Args:
            game_id (str): The game.
            game_input (GameInput): What was asked of it, and when.

        Returns:
            Outcome: The game now and what happened, or the reason the
                input was refused.

        Raises:
            GameNotFoundError: If there is no such game.
            StaleGameError: If the game kept changing on every attempt.
        """
        for _ in range(MAX_ATTEMPTS):
            state = await self._store.load(game_id)
            if state is None:
                raise GameNotFoundError(game_id)
            outcome = apply(state, game_input)
            if isinstance(outcome, Rejected):
                return outcome
            if outcome.state is not state:
                try:
                    await self._store.save(outcome.state, replacing=state.version)
                except StaleGameError:
                    pause = random.uniform(0, LONGEST_PAUSE_SECONDS)  # noqa: S311 (no secret)
                    await asyncio.sleep(pause)
                    continue
            # The alarm comes first: if what follows fails, the game
            # still goes on. It is set even if nothing changed, because
            # a tick that came early has used up the last one.
            version = outcome.state.version
            await self._runner.wake(game_id, next_deadline(outcome.state), version=version)
            if outcome.state is not state:
                await self._bus.publish(outcome.events)
                await self._broadcaster.changed(game_id, version=version)
            return outcome
        raise StaleGameError(game_id)

    async def wake(self, game_id: str, at: datetime) -> None:
        """Tell a game the time. The game runner calls this.

        Args:
            game_id (str): The game.
            at (datetime): The time now.
        """
        await self.apply(game_id, Tick(at=at))
