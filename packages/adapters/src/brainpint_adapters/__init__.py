"""Adapters for the game core's ports, shared by the services.

Django creates games, the game API changes them and the game runner
wakes them, so all three need the same adapters. They live here, not in
the game core, which stays free of I/O.
"""

from datetime import timedelta

# How long Redis keeps a game after its last change, and an event after
# it is published. Both hold nicknames, so neither is kept for long.
KEEP_FOR = timedelta(hours=24)
