"""What the big screen shows, worked out from a game and the time.

The game core decides what the room may see (`BigScreenView`). This
adds what depends on the clock or is only about layout: which of the
seven screens to show, the countdown, and how many names will fit.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from itertools import groupby

from game_core.scoring import LeaderboardRow
from game_core.state import GameState, Phase
from game_core.timing import next_deadline
from game_core.views import BigScreenView, big_screen_view

# What fits on the screen and can still be read across a pub.
MOST_CHIPS = 24
MOST_ROWS = 8


class Stage(StrEnum):
    """Which screen is up. Each has a template of the same name.

    Attributes:
        LOBBY (str): How to join, and who has.
        INTRO (str): A round's title.
        QUESTION (str): A question, with the countdown.
        REVEAL (str): Its right answer.
        LEADERBOARD (str): The standings at the end of a round.
        FINAL (str): The winner and the podium.
        CANCELLED (str): The host ended the game early.
    """

    LOBBY = "lobby"
    INTRO = "intro"
    QUESTION = "question"
    REVEAL = "reveal"
    LEADERBOARD = "leaderboard"
    FINAL = "final"
    CANCELLED = "cancelled"


_STAGES = {
    Phase.LOBBY: Stage.LOBBY,
    Phase.ROUND_INTRO: Stage.INTRO,
    Phase.QUESTION_OPEN: Stage.QUESTION,
    Phase.QUESTION_CLOSED: Stage.REVEAL,
    Phase.FINISHED: Stage.FINAL,
    Phase.CANCELLED: Stage.CANCELLED,
}


@dataclass(frozen=True, slots=True, kw_only=True)
class Chip:
    """A player's name in the lobby.

    Attributes:
        nickname (str): The name.
        colour (str): "a" to "d", after the answers' colours. It means
            nothing, and stays the same as others join.
    """

    nickname: str
    colour: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PodiumStep:
    """One step of the podium. Players who tie share it.

    Attributes:
        rank (int): Their place, which may skip a number after a tie.
        names (str): Who they are, for example "Tom & Priya".
        score (int): Their points.
    """

    rank: int
    names: str
    score: int


def join_names(names: Sequence[str]) -> str:
    """Write some names in a few words.

    Args:
        names (Sequence[str]): At least one name.

    Returns:
        str: "Tom", "Tom & Priya" or "Tom, Priya & 3 more".
    """
    if len(names) > 2:
        return f"{names[0]}, {names[1]} & {len(names) - 2} more"
    return " & ".join(names)


@dataclass(frozen=True, slots=True, kw_only=True)
class Screen:
    """The big screen at one moment.

    Attributes:
        stage (Stage): Which screen is up.
        view (BigScreenView): What the room may see.
        seconds_left (int): The countdown; 0 when nothing is timed, or
            once only players with extra time are left.
        waiting_for (int): How many players with extra time are still
            to answer, once everyone else's time has run out.
    """

    stage: Stage
    view: BigScreenView
    seconds_left: int
    waiting_for: int

    @property
    def key(self) -> str:
        """Name this screen, so a browser can say what it is showing.

        Returns:
            str: For example "12-question-14". Two screens of a game
                with the same key look the same.
        """
        return f"{self.view.version}-{self.stage}-{self.seconds_left}"

    @property
    def template(self) -> str:
        """Find the stage's template.

        Returns:
            str: Its name.
        """
        return f"games/screen/{self.stage}.html"

    @property
    def chips(self) -> list[Chip]:
        """List the latest players to join, the newest last.

        Returns:
            list[Chip]: At most 24, so that a new player always sees
                their own name appear.
        """
        chips = [
            Chip(nickname=nickname, colour="abcd"[index % 4])
            for index, nickname in enumerate(self.view.players)
        ]
        return chips[-MOST_CHIPS:]

    @property
    def more_players(self) -> int:
        """Count the players with no chip.

        Returns:
            int: How many there are.
        """
        return max(0, len(self.view.players) - MOST_CHIPS)

    @property
    def right_count(self) -> int:
        """Count the players who were right.

        Returns:
            int: How many there are; 0 unless a question has closed.
        """
        question = self.view.question
        right = question.correct_option_id if question else None
        return sum(each.count for each in self.view.option_counts if each.option_id == right)

    @property
    def votes(self) -> str:
        """Say how many chose each option.

        Returns:
            str: For example "A 4 · B 1".
        """
        counts = {each.option_id: each.count for each in self.view.option_counts}
        options = self.view.question.options if self.view.question else ()
        return " · ".join(f"{each.letter} {counts.get(each.option_id, 0)}" for each in options)

    @property
    def top_rows(self) -> tuple[LeaderboardRow, ...]:
        """List the best players.

        Returns:
            tuple[LeaderboardRow, ...]: At most 8.
        """
        return self.view.leaderboard[:MOST_ROWS]

    @property
    def more_rows(self) -> int:
        """Count the players below the last row.

        Returns:
            int: How many there are.
        """
        return max(0, len(self.view.leaderboard) - MOST_ROWS)

    @property
    def podium(self) -> list[PodiumStep]:
        """Put the best three scores on the podium.

        Returns:
            list[PodiumStep]: At most three, the winners first. Empty
                if nobody scored.
        """
        scored = [row for row in self.view.leaderboard if row.score]
        steps = [
            PodiumStep(
                rank=rank, names=join_names([row.nickname for row in rows]), score=rows[0].score
            )
            for rank, rows in (
                (rank, list(group)) for rank, group in groupby(scored, lambda row: row.rank)
            )
        ]
        return steps[:3]

    @property
    def headline(self) -> str:
        """Announce the result.

        Returns:
            str: For example "Aisha wins! 🎉".
        """
        if not self.podium:
            return "Nobody scored this time!"
        winners = [row for row in self.view.leaderboard if row.rank == 1]
        verb = "wins" if len(winners) == 1 else "tie"
        return f"{self.podium[0].names} {verb}! 🎉"


def show(state: GameState, now: datetime) -> Screen:
    """Work out what the big screen shows.

    Args:
        state (GameState): The game.
        now (datetime): The time now.

    Returns:
        Screen: The screen.
    """
    view = big_screen_view(state)
    stage = _STAGES[view.phase]
    if view.leaderboard_at is not None and now >= view.leaderboard_at:
        stage = Stage.LEADERBOARD
    left = (view.closes_at - now).total_seconds() if view.closes_at else 0
    seconds_left = max(0, math.ceil(left))
    # A closing time still to come after the countdown is someone's
    # extra time. Once it has passed, the game runner is about to close
    # the question, and the room is waiting for nobody.
    closes = next_deadline(state) if stage is Stage.QUESTION else None
    late = seconds_left == 0 and closes is not None and closes > now
    return Screen(
        stage=stage,
        view=view,
        seconds_left=seconds_left,
        waiting_for=len(view.players) - view.answered_count if late else 0,
    )
