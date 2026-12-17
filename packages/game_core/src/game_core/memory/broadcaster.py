"""A broadcaster for screens that poll, so don't need telling."""


class NoBroadcaster:
    """Tells nobody. Screens find out when they next ask."""

    async def changed(self, game_id: str, *, version: int) -> None:
        """Do nothing.

        Args:
            game_id (str): The game that changed.
            version (int): Its new version.
        """
