"""Player tokens: how a phone proves which player it is.

A token is a JSON Web Token signed with a secret only the game API
knows. Anyone can read one, but nobody else can make or change one. It
says only which game and which player, so it holds nothing personal.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

import jwt

# Nobody knows when a game will end, so this is a generous limit. Once
# a game is over, or gone from Redis, its tokens are no use anyway.
TOKEN_LASTS = timedelta(hours=24)

_ALGORITHM = "HS256"

# Says what the token is for, so a token made for something else, even
# with the same secret, is refused.
_AUDIENCE = "brainpint-player"


class InvalidTokenError(Exception):
    """The token is missing, damaged, forged or out of date."""


@dataclass(frozen=True, slots=True)
class PlayerIdentity:
    """Who a token belongs to.

    Attributes:
        game_id (str): The game they joined.
        player_id (str): Their random ID in that game.
    """

    game_id: str
    player_id: str


class PlayerTokens:
    """Makes player tokens and checks them."""

    def __init__(self, secret: str) -> None:
        """Choose the secret to sign with.

        Args:
            secret (str): The secret. Changing it makes every token
                already given out invalid.
        """
        self._secret = secret

    def issue(self, identity: PlayerIdentity, at: datetime) -> str:
        """Make a token for a player who has just joined.

        Args:
            identity (PlayerIdentity): The player.
            at (datetime): The time now.

        Returns:
            str: The token, which works for 24 hours.
        """
        claims = {
            "aud": _AUDIENCE,
            "sub": identity.player_id,
            "game": identity.game_id,
            "exp": at + TOKEN_LASTS,
        }
        return jwt.encode(claims, self._secret, algorithm=_ALGORITHM)

    def read(self, token: str) -> PlayerIdentity:
        """Check a token and say whose it is.

        Args:
            token (str): What the phone sent.

        Returns:
            PlayerIdentity: The player it was made for.

        Raises:
            InvalidTokenError: If we didn't make it, or it has expired.
        """
        try:
            claims = jwt.decode(
                token,
                self._secret,
                # Never trust the algorithm the token itself names.
                algorithms=[_ALGORITHM],
                audience=_AUDIENCE,
                options={"require": ["aud", "sub", "game", "exp"]},
            )
        except jwt.InvalidTokenError as error:
            raise InvalidTokenError from error
        return PlayerIdentity(game_id=claims["game"], player_id=claims["sub"])
