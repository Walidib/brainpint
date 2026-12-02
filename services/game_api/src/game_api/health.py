"""The game API's health check."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel
from redis.asyncio import Redis
from redis.exceptions import RedisError

router = APIRouter(tags=["health"])


class Health(BaseModel):
    """The health check's answer.

    Attributes:
        status (Literal["ok", "error"]): "ok" when every dependency
            answers, otherwise "error".
        redis (Literal["ok", "unavailable"]): Whether Redis answered a
            ping.
    """

    status: Literal["ok", "error"]
    redis: Literal["ok", "unavailable"]


def get_redis(request: Request) -> Redis:
    """Give a route the Redis client opened when the app started.

    Args:
        request (Request): The incoming request, whose app holds the
            client in `app.state.redis`.

    Returns:
        Redis: The app's shared asyncio Redis client.
    """
    redis: Redis = request.app.state.redis
    return redis


@router.get(
    "/healthz",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": Health}},
)
async def healthz(redis: Annotated[Redis, Depends(get_redis)], response: Response) -> Health:
    """Report whether the game API is up and can reach Redis.

    Load balancers, Kubernetes probes and Docker health checks call
    this to decide whether to send traffic to the instance.

    Args:
        redis (Redis): The app's Redis client, from `get_redis`.
        response (Response): The outgoing response, whose status code
            is set to 503 when Redis does not answer.

    Returns:
        Health: status "ok" with a 200 when Redis answers a ping, or
            status "error" with a 503 when it doesn't.
    """
    try:
        await redis.ping()
    except RedisError, OSError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Health(status="error", redis="unavailable")
    return Health(status="ok", redis="ok")
