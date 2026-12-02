"""Typed settings for the game API, read from environment variables."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """The game API's settings.

    Each field reads the environment variable of the same name in
    upper case, so `redis_url` comes from REDIS_URL. The defaults
    point at the Docker Compose services, so local runs and tests need
    no `.env` file. Settings are frozen once read.

    Attributes:
        redis_url (str): Where the game state store lives, for example
            "redis://localhost:6380/0".
        redis_timeout_seconds (float): How long to wait to connect to
            Redis, or for it to answer, before giving up.
    """

    model_config = SettingsConfigDict(frozen=True)

    redis_url: str = "redis://localhost:6380/0"
    redis_timeout_seconds: float = 2.0
