"""Typed settings for the workers, read from environment variables."""

import tempfile
from pathlib import Path
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """The workers' settings.

    Each field reads the environment variable of the same name in
    upper case. The defaults point at the Docker Compose services. An
    empty variable counts as not set.

    Attributes:
        brainpint_env (Literal["development", "test", "production"]):
            Where this is running.
        redis_url (str): Where games and their alarms live.
        redis_timeout_seconds (float): How long to wait to connect to
            Redis, or for it to answer, before giving up.
        redis_prefix (str): What every key starts with. It must match
            Django's and the game API's.
        heartbeat_file (Path): A file touched each time the worker has
            looked for work, which the health check reads.
    """

    model_config = SettingsConfigDict(
        frozen=True, hide_input_in_errors=True, env_ignore_empty=True
    )

    brainpint_env: Literal["development", "test", "production"] = "development"
    redis_url: str = "redis://localhost:6380/0"
    redis_timeout_seconds: float = 2.0
    redis_prefix: str = "brainpint"
    heartbeat_file: Path = Path(tempfile.gettempdir()) / "brainpint-game-runner"

    @model_validator(mode="after")
    def _check_production(self) -> Self:
        """Refuse to run production on the local Redis address.

        Returns:
            Self: The settings, unchanged.

        Raises:
            ValueError: If production has no Redis of its own.
        """
        if self.brainpint_env == "production" and "redis_url" not in self.model_fields_set:
            raise ValueError("REDIS_URL must be set in production")
        return self
