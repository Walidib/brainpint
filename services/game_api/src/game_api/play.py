"""What a player's phone calls: join, look, and answer.

The rules are in the game core. These routes check who is asking and
turn the core's answers into HTTP.
"""

from datetime import datetime
from hashlib import sha256
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from game_api.dependencies import Games, GameTurns, Guesses, Identity, Now, Store, Tokens
from game_api.problems import Problem, ProblemError, no_such_game, refused
from game_api.tokens import PlayerIdentity
from game_api.turns import Turns
from game_core.inputs import GameInput, JoinGame, SubmitAnswer
from game_core.rules import Outcome, Refusal, Rejected
from game_core.service import GameNotFoundError, GameService
from game_core.state import GameState, TimeAllowance
from game_core.views import PlayerView, player_view


def _never_cache(response: Response) -> None:
    """Stop browsers and proxies keeping a player's view.

    Args:
        response (Response): The outgoing response.
    """
    response.headers["Cache-Control"] = "no-store"


def _problems(*statuses: HTTPStatus) -> dict[int | str, dict[str, Any]]:
    """List a route's errors, for the API's documentation.

    Args:
        *statuses (HTTPStatus): The statuses it may answer with,
            besides 422 and 503, which every route may.

    Returns:
        dict[int | str, dict[str, Any]]: FastAPI's `responses`.
    """
    always = (HTTPStatus.UNPROCESSABLE_ENTITY, HTTPStatus.SERVICE_UNAVAILABLE)
    return {int(status): {"model": Problem} for status in (*statuses, *always)}


router = APIRouter(prefix="/api", tags=["play"], dependencies=[Depends(_never_cache)])

# Far more than a real code or nickname, which the core checks properly.
type Code = Annotated[str, Field(max_length=20)]
type Nickname = Annotated[str, Field(max_length=200)]
type Id = Annotated[str, Field(max_length=100)]
# Long enough that nobody can guess another phone's key.
type JoinKey = Annotated[str, Field(pattern=r"^[0-9A-Za-z_-]{22,64}$")]


class JoinRequest(BaseModel):
    """What someone types to join.

    Attributes:
        code (str): The game's code. Spaces and small letters are fine.
        nickname (str): The name to show on the big screen.
        join_key (str): A random secret made by the phone. If the reply
            to joining is lost, sending the same key again carries on
            as the same player.
        extra_time (TimeAllowance): Extra time to answer, as a
            percentage: 0, 50, 100 or 200. Nobody else is told.
    """

    code: Code
    nickname: Nickname
    join_key: JoinKey
    extra_time: TimeAllowance = 0


class AnswerRequest(BaseModel):
    """A player's answer.

    Attributes:
        question_id (str): The question they were shown, so a slow
            phone can't answer the next one by mistake.
        option_id (str): The option they chose.
    """

    question_id: Id
    option_id: Id


class PlayerState(BaseModel):
    """The game, as one player may see it.

    Attributes:
        now (datetime): The server's time. A phone counts down from
            this to `answer_by`, as its own clock may be wrong.
        view (PlayerView): What to show. Its `version` changes when
            the game does.
    """

    now: datetime
    view: PlayerView


class Joined(PlayerState):
    """The game, for someone who has just joined it.

    Attributes:
        token (str): Proves who they are from now on. The phone keeps
            it, so a refresh or a lost signal doesn't lose their place.
    """

    token: str


def _view(state: GameState, player_id: str) -> PlayerView:
    """Show a game to a player.

    Args:
        state (GameState): The game.
        player_id (str): The player.

    Returns:
        PlayerView: What they may see.

    Raises:
        ProblemError: A 401, if they aren't in the game.
    """
    view = player_view(state, player_id)
    if view is None:
        raise refused(Refusal.UNKNOWN_PLAYER)
    return view


def _player_id(game_id: str, join_key: str) -> str:
    """Work out a player's ID from the key their phone made.

    The same key always gives the same player, which is what makes
    joining safe to repeat. The ID doesn't give the key away.

    Args:
        game_id (str): The game.
        join_key (str): The phone's secret.

    Returns:
        str: 32 characters that look random.
    """
    return sha256(f"{game_id}:{join_key}".encode()).hexdigest()[:32]


async def _apply(games: GameService, turns: Turns, game_id: str, game_input: GameInput) -> Outcome:
    """Give an input to a game.

    Args:
        games (GameService): Changes games by the rules.
        turns (Turns): Makes changes to the same game take turns.
        game_id (str): The game.
        game_input (GameInput): What the player did.

    Returns:
        Outcome: The game afterwards, or why the rules refused.

    Raises:
        ProblemError: If the game is gone.
    """
    try:
        async with turns.at(game_id):
            return await games.apply(game_id, game_input)
    except GameNotFoundError as error:
        raise no_such_game() from error


@router.post(
    "/join",
    status_code=HTTPStatus.CREATED,
    responses=_problems(HTTPStatus.NOT_FOUND, HTTPStatus.CONFLICT, HTTPStatus.TOO_MANY_REQUESTS),
)
async def join(
    wanted: JoinRequest,
    request: Request,
    store: Store,
    games: Games,
    turns: GameTurns,
    guesses: Guesses,
    tokens: Tokens,
    now: Now,
) -> Joined:
    """Join a game with its code and a nickname.

    A phone that has already joined with this key is let back in as the
    player it was, under the nickname it had then.

    Args:
        wanted (JoinRequest): The code, nickname, key and extra time.
        request (Request): Has the caller's address.
        store (RedisGameStore): Finds the game.
        games (GameService): Adds the player.
        turns (Turns): Keeps changes to the game in turn.
        guesses (GuessLimit): Counts wrong codes.
        tokens (PlayerTokens): Makes the token.
        now (datetime): The time now.

    Returns:
        Joined: The player's token, and the game as they see it.

    Raises:
        ProblemError: If there is no such game, the rules refuse the
            player, or this address has tried too many wrong codes.
    """
    address = request.client.host if request.client else "unknown"
    if seconds := await guesses.wait(address):
        raise ProblemError(
            HTTPStatus.TOO_MANY_REQUESTS,
            "too_many_wrong_codes",
            "Too many wrong codes. Wait a minute, then try again.",
            {"Retry-After": str(seconds)},
        )
    game_id = await store.find("".join(wanted.code.split()).upper())
    if game_id is None:
        await guesses.record(address)
        raise no_such_game()
    identity = PlayerIdentity(game_id=game_id, player_id=_player_id(game_id, wanted.join_key))
    outcome = await _apply(
        games,
        turns,
        game_id,
        JoinGame(
            at=now,
            player_id=identity.player_id,
            nickname=wanted.nickname,
            time_allowance=wanted.extra_time,
        ),
    )
    if isinstance(outcome, Rejected):
        if outcome.reason is not Refusal.ALREADY_JOINED:
            raise refused(outcome.reason)
        view = (await look(identity, store, now)).view
    else:
        view = _view(outcome.state, identity.player_id)
    return Joined(now=now, view=view, token=tokens.issue(identity, now))


@router.get(
    "/state",
    responses=_problems(HTTPStatus.UNAUTHORIZED, HTTPStatus.NOT_FOUND),
)
async def look(identity: Identity, store: Store, now: Now) -> PlayerState:
    """Show the game to the player asking.

    Phones call this every second or two, so it reads Redis only once.

    Args:
        identity (PlayerIdentity): The player, from their token.
        store (RedisGameStore): Reads the game.
        now (datetime): The time now.

    Returns:
        PlayerState: What their phone may show.

    Raises:
        ProblemError: If the token is no good or the game has expired.
    """
    game = await store.load(identity.game_id)
    if game is None:
        raise no_such_game()
    return PlayerState(now=now, view=_view(game, identity.player_id))


@router.put(
    "/answer",
    responses=_problems(HTTPStatus.UNAUTHORIZED, HTTPStatus.NOT_FOUND, HTTPStatus.CONFLICT),
)
async def answer(
    chosen: AnswerRequest, identity: Identity, games: Games, turns: GameTurns, now: Now
) -> PlayerState:
    """Answer the open question, or change an answer.

    It is a PUT because sending the same answer twice does no harm, so
    a phone with a poor signal can simply try again.

    Args:
        chosen (AnswerRequest): The question and the option.
        identity (PlayerIdentity): The player, from their token.
        games (GameService): Records the answer.
        turns (Turns): Keeps changes to the game in turn.
        now (datetime): The time now, which decides if it's too late.

    Returns:
        PlayerState: The game as they see it, with their answer.

    Raises:
        ProblemError: If the rules refuse it, the token is no good or
            the game has expired.
    """
    outcome = await _apply(
        games,
        turns,
        identity.game_id,
        SubmitAnswer(
            at=now,
            player_id=identity.player_id,
            question_id=chosen.question_id,
            option_id=chosen.option_id,
        ),
    )
    if isinstance(outcome, Rejected):
        raise refused(outcome.reason)
    return PlayerState(now=now, view=_view(outcome.state, identity.player_id))
