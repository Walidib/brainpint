"""Typed settings for the game API, read from environment variables."""

from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Anyone can read this, so production refuses to start with it.
LOCAL_SECRET = "insecure-local-development-only-secret"  # noqa: S105 (not a real secret)

# Where `npm run build` leaves the player page, in a checkout of the
# repository. The Docker image sets PLAYER_PAGE to its own copy.
BUILT_PAGE = Path(__file__).parents[4] / "frontend" / "player" / "dist"

# HS256 keys should be at least as long as the hash: 32 bytes.
MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    """The game API's settings.

    Each field reads the environment variable of the same name in
    upper case, so `redis_url` comes from REDIS_URL. The defaults
    point at the Docker Compose services, so local runs and tests need
    no `.env` file. An empty variable counts as not set. Settings are
    frozen once read.

    Attributes:
        brainpint_env (Literal["development", "test", "production"]):
            Where this is running. Production insists on its own
            secret and Redis.
        redis_url (str): Where the game state store lives, for example
            "redis://localhost:6380/0".
        redis_timeout_seconds (float): How long to wait to connect to
            Redis, or for it to answer, before giving up.
        redis_prefix (str): What every key starts with. It must match
            Django's, as they share the games.
        player_token_secret (SecretStr): What player tokens are signed
            with. Pydantic hides it if the settings are printed.
        player_page (Path): The folder that holds the built player
            page.
    """

    # Errors must not repeat the values: one of them is a secret.
    model_config = SettingsConfigDict(
        frozen=True, hide_input_in_errors=True, env_ignore_empty=True
    )

    brainpint_env: Literal["development", "test", "production"] = "development"
    redis_url: str = "redis://localhost:6380/0"
    redis_timeout_seconds: float = 2.0
    redis_prefix: str = "brainpint"
    player_token_secret: SecretStr = SecretStr(LOCAL_SECRET)
    player_page: Path = BUILT_PAGE

    @model_validator(mode="after")
    def _check_production(self) -> Self:
        """Refuse to run production on the local defaults.

        Returns:
            Self: The settings, unchanged.

        Raises:
            ValueError: If production has no Redis of its own, or no
                secret of its own that is long enough.
        """
        if self.brainpint_env != "production":
            return self
        if "redis_url" not in self.model_fields_set:
            raise ValueError("REDIS_URL must be set in production")
        secret = self.player_token_secret.get_secret_value()
        if secret == LOCAL_SECRET or len(secret) < MIN_SECRET_LENGTH:
            raise ValueError(
                "PLAYER_TOKEN_SECRET must be set in production, to at least "
                f"{MIN_SECRET_LENGTH} characters"
            )
        return self
