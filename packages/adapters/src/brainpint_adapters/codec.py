"""Turns games and events into JSON, and back.

Pydantic reads the game core's dataclasses as they are, so the core
doesn't need to know about JSON. Reading checks every value: the
dataclasses' own checks run again, so a damaged game is refused, not
played.
"""

import json
from typing import get_args

from pydantic import TypeAdapter

from game_core.events import GameEvent
from game_core.state import GameState

_STATE = TypeAdapter(GameState)

# Every kind of event, by the name it has on the event bus.
_EVENTS: dict[str, TypeAdapter[GameEvent]] = {
    event.type: TypeAdapter(event) for event in get_args(GameEvent.__value__)
}


def encode_state(state: GameState) -> bytes:
    """Write a game as JSON, with its questions and answers.

    Args:
        state (GameState): The game.

    Returns:
        bytes: The JSON.
    """
    return _STATE.dump_json(state)


def decode_state(data: bytes | str) -> GameState:
    """Read a game from JSON.

    Args:
        data (bytes | str): JSON from `encode_state()`.

    Returns:
        GameState: A game equal to the one that was written.

    Raises:
        pydantic.ValidationError: If it isn't a valid game.
    """
    return _STATE.validate_json(data)


def encode_event(event: GameEvent) -> bytes:
    """Write an event as JSON, with its type so it can be read back.

    Args:
        event (GameEvent): The event.

    Returns:
        bytes: For example `{"type": "game.started", "event": {...}}`.
    """
    body = _EVENTS[event.type].dump_python(event, mode="json")
    return json.dumps({"type": event.type, "event": body}).encode()


def decode_event(data: bytes | str) -> GameEvent:
    """Read an event from JSON.

    Args:
        data (bytes | str): JSON from `encode_event()`.

    Returns:
        GameEvent: An event equal to the one that was written.

    Raises:
        KeyError: If there is no such type of event.
        pydantic.ValidationError: If its details aren't valid.
    """
    message = json.loads(data)
    return _EVENTS[message["type"]].validate_python(message["event"])
