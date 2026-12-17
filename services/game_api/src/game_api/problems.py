"""Errors, always in the same shape: a reason and a message.

The reason is for the phone's code and never changes. The message is
for the player, so it says what to do next.
"""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from redis.exceptions import RedisError

from game_core.ports import StaleGameError
from game_core.rules import Refusal


class Problem(BaseModel):
    """What every error's body looks like.

    Attributes:
        reason (str): A fixed name for what went wrong, for example
            "nickname_taken".
        message (str): The same for the player, in plain English.
    """

    reason: str
    message: str


class ProblemError(Exception):
    """Stops a request and answers it with a `Problem`.

    Attributes:
        status (HTTPStatus): The answer's status.
        problem (Problem): The answer's body.
        headers (dict[str, str]): Extra headers for the answer.
    """

    def __init__(
        self, status: HTTPStatus, reason: str, message: str, headers: dict[str, str] | None = None
    ) -> None:
        """Say what went wrong.

        Args:
            status (HTTPStatus): The answer's status.
            reason (str): The problem's fixed name.
            message (str): What to tell the player.
            headers (dict[str, str] | None): Extra headers, if any.
        """
        super().__init__(reason)
        self.status = status
        self.problem = Problem(reason=reason, message=message)
        self.headers = headers or {}


_CONFLICT, _UNPROCESSABLE = HTTPStatus.CONFLICT, HTTPStatus.UNPROCESSABLE_ENTITY

# Every refusal that joining or answering can meet. The rest belong to
# the host's inputs or, for "already_joined", can't happen: each join
# makes a new player ID.
_REFUSALS: dict[Refusal, tuple[HTTPStatus, str]] = {
    Refusal.GAME_OVER: (_CONFLICT, "This game is over."),
    Refusal.GAME_FULL: (_CONFLICT, "This game is full."),
    Refusal.NICKNAME_TAKEN: (_CONFLICT, "Someone here has that nickname. Choose another."),
    Refusal.NICKNAME_INVALID: (
        _UNPROCESSABLE,
        "Choose a nickname of 1 to 20 letters, numbers or symbols.",
    ),
    Refusal.UNKNOWN_PLAYER: (HTTPStatus.UNAUTHORIZED, "You aren't in this game. Join it again."),
    Refusal.WRONG_PHASE: (_CONFLICT, "There is no question to answer just now."),
    Refusal.WRONG_QUESTION: (_CONFLICT, "That question has closed."),
    Refusal.UNKNOWN_OPTION: (_UNPROCESSABLE, "That isn't one of the answers."),
    Refusal.TOO_LATE: (_CONFLICT, "Time is up for this question."),
}


def refused(reason: Refusal) -> ProblemError:
    """Turn the game core's refusal into an error.

    Args:
        reason (Refusal): Why the input was refused.

    Returns:
        ProblemError: The error to raise.
    """
    status, message = _REFUSALS[reason]
    return ProblemError(status, reason.value, message)


def no_such_game() -> ProblemError:
    """Say that a game can't be found, or has expired.

    Returns:
        ProblemError: The error to raise.
    """
    return ProblemError(
        HTTPStatus.NOT_FOUND, "game_not_found", "We can't find that game. Check the code."
    )


def _answer(error: ProblemError) -> JSONResponse:
    """Write an error as a response.

    Args:
        error (ProblemError): The error.

    Returns:
        JSONResponse: The response, which is never cached.
    """
    return JSONResponse(
        error.problem.model_dump(),
        status_code=error.status,
        headers={"Cache-Control": "no-store", **error.headers},
    )


def add_problem_handlers(app: FastAPI) -> None:
    """Make every expected error answer with a `Problem`.

    Args:
        app (FastAPI): The app.
    """

    @app.exception_handler(ProblemError)
    async def on_problem(request: Request, error: ProblemError) -> JSONResponse:
        """Answer an error raised by our own code.

        Args:
            request (Request): The request.
            error (ProblemError): What went wrong.

        Returns:
            JSONResponse: The problem.
        """
        return _answer(error)

    @app.exception_handler(RequestValidationError)
    async def on_invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        """Answer a request that isn't the right shape.

        FastAPI's own answer repeats what was sent. That may be a
        nickname, or text that can't be written back as JSON at all.

        Args:
            request (Request): The request.
            error (RequestValidationError): What was wrong with it.

        Returns:
            JSONResponse: A 422, naming the fields but not their values.
        """
        fields = sorted({str(each["loc"][-1]) for each in error.errors()})
        message = f"Check these and try again: {', '.join(fields)}."
        return _answer(ProblemError(_UNPROCESSABLE, "invalid_request", message))

    @app.exception_handler(RedisError)
    @app.exception_handler(StaleGameError)
    async def on_unavailable(request: Request, error: Exception) -> JSONResponse:
        """Answer when Redis is down, or a game is too busy.

        Args:
            request (Request): The request.
            error (Exception): What happened.

        Returns:
            JSONResponse: A 503, asking the phone to try again.
        """
        return _answer(
            ProblemError(
                HTTPStatus.SERVICE_UNAVAILABLE,
                "unavailable",
                "We can't reach the game just now. Try again.",
                {"Retry-After": "1"},
            )
        )
