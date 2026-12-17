"""Ports: what brainpint needs from the outside world.

Each is a small interface (`typing.Protocol`). An adapter provides it
with real technology, such as Redis or DynamoDB, and lives in the
service that uses it. `game_core.memory` has versions that need nothing
at all, for tests.

The ports used while a game is being played are async, because the game
API and the game runner are. The two used by Django are not.
"""

from game_core.ports.broadcaster import Broadcaster
from game_core.ports.event_bus import EventBus
from game_core.ports.game_runner import GameRunner
from game_core.ports.game_store import CodeTakenError, GameStore, StaleGameError
from game_core.ports.payments import (
    BadSignatureError,
    Checkout,
    Payments,
    PaymentSucceeded,
    Product,
)
from game_core.ports.question_generator import DraftQuestion, QuestionGenerator, TopicRefusedError

__all__ = [
    "BadSignatureError",
    "Broadcaster",
    "Checkout",
    "CodeTakenError",
    "DraftQuestion",
    "EventBus",
    "GameRunner",
    "GameStore",
    "PaymentSucceeded",
    "Payments",
    "Product",
    "QuestionGenerator",
    "StaleGameError",
    "TopicRefusedError",
]
