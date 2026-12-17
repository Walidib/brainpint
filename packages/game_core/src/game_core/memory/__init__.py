"""In-memory adapters: every port, with nothing to install or start.

They are for tests, and for trying things out on one machine. They keep
everything in this process, so it is gone when the process ends.
"""

from game_core.memory.broadcaster import NoBroadcaster
from game_core.memory.event_bus import MemoryEventBus
from game_core.memory.game_runner import FakeClock, FakeRunner
from game_core.memory.game_store import MemoryGameStore
from game_core.memory.payments import FakePayments
from game_core.memory.question_generator import FakeQuestionGenerator

__all__ = [
    "FakeClock",
    "FakePayments",
    "FakeQuestionGenerator",
    "FakeRunner",
    "MemoryEventBus",
    "MemoryGameStore",
    "NoBroadcaster",
]
