"""Download questions from the Open Trivia Database (opentdb.com).

The questions are under CC BY-SA 4.0. They are downloaded once into
JSON files in `data/opentdb/` (a snapshot kept in the repo), and the
seed command reads those files, so seeding needs no network.

The API allows one call every 5 seconds from an address and at most
50 questions a call. A session token makes it hand out each question
once only, so asking again pages through a category.
"""

import base64
import json
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

BASE_URL = "https://opentdb.com"
SOURCE_NAME = "Open Trivia Database"
SOURCE_URL = "https://opentdb.com/"
LICENCE_NAME = "CC BY-SA 4.0"
LICENCE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"

# Where the snapshot files are kept, beside this module.
DATA_DIR = Path(__file__).parent / "data" / "opentdb"

MAX_PER_CALL = 50
# The API asks for 5 seconds between calls; a little more is safer.
SECONDS_BETWEEN_CALLS = 5.5
# How often to wait and try again when the API says "too fast".
RATE_LIMIT_RETRIES = 3

# A generic name for the API's logs; nothing about who runs it.
USER_AGENT = "brainpint-fetch/1.0"

# The API's response codes we handle (https://opentdb.com/api_config.php).
# Any other code (2, invalid parameter; 3, token not found) is an error.
OK = 0
NO_RESULTS = 1
TOKEN_EMPTY = 4
RATE_LIMITED = 5


@dataclass(frozen=True)
class SourceCategory:
    """One OpenTDB category that we download.

    Attributes:
        id (int): OpenTDB's number for it.
        slug (str): The snapshot file's name, without ".json".
        name (str): OpenTDB's name for it.
    """

    id: int
    slug: str
    name: str


# The categories downloaded. Which of our categories each one fills is
# decided by the seed command, not here.
CATEGORIES = (
    SourceCategory(21, "sports", "Sports"),
    SourceCategory(12, "music", "Entertainment: Music"),
    SourceCategory(11, "film", "Entertainment: Film"),
    SourceCategory(25, "art", "Art"),
    SourceCategory(10, "books", "Entertainment: Books"),
    SourceCategory(13, "musicals-and-theatres", "Entertainment: Musicals & Theatres"),
)

# The type of a function that GETs a URL and returns its JSON.
type FetchJson = Callable[[str], dict[str, Any]]


class OpenTDBError(Exception):
    """The API answered with an error we can't work around."""


def fetch_json(url: str) -> dict[str, Any]:
    """GET a URL from the API and read its JSON.

    Args:
        url (str): An address under `BASE_URL`.

    Returns:
        dict[str, Any]: The decoded JSON object.

    Raises:
        OpenTDBError: If the address isn't the API's.
    """
    if not url.startswith(f"{BASE_URL}/"):
        raise OpenTDBError(f"Not an OpenTDB address: {url}")
    # The check above means only the API's https address is opened,
    # never a file: or other address, which is what ruff's S310 warns
    # about.
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        data: dict[str, Any] = json.load(response)
    return data


def _text(value: str) -> str:
    """Decode one base64 text from the API.

    Args:
        value (str): The text in base64.

    Returns:
        str: The plain text.
    """
    return base64.b64decode(value).decode("utf-8")


def decode(result: dict[str, Any]) -> dict[str, Any]:
    """Decode one question that the API sent in base64.

    Base64 is asked for because the default answer is full of HTML
    codes such as "&quot;", which would need undoing anyway.

    Args:
        result (dict[str, Any]): A question from the API, every text
            in base64.

    Returns:
        dict[str, Any]: The question with plain text: its type
            ("multiple" or "boolean"), difficulty, question, correct
            answer and list of incorrect answers.
    """
    return {
        "type": _text(result["type"]),
        "difficulty": _text(result["difficulty"]),
        "question": _text(result["question"]),
        "correct_answer": _text(result["correct_answer"]),
        "incorrect_answers": [_text(answer) for answer in result["incorrect_answers"]],
    }


class Client:
    """Calls the API at the pace it allows.

    Attributes:
        calls (int): How many calls have been made so far.
    """

    def __init__(
        self,
        fetch: FetchJson = fetch_json,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Set up the client.

        Args:
            fetch (FetchJson): Gets a URL's JSON; tests pass a fake.
            sleep (Callable[[float], None]): Waits a number of seconds;
                tests pass one that doesn't.
        """
        self._fetch = fetch
        self._sleep = sleep
        self.calls = 0

    def call(self, path: str, **params: str | int) -> dict[str, Any]:
        """Make one call, waiting first if another came before it.

        Args:
            path (str): The page, for example "api.php".
            **params (str | int): The query string's values.

        Returns:
            dict[str, Any]: The answer, whose response code is 0
                (success), 1 (no results) or 4 (token used up).

        Raises:
            OpenTDBError: If the parameters or the token are refused,
                or the API still says "too fast" after a few waits.
        """
        url = f"{BASE_URL}/{path}?{urllib.parse.urlencode(params)}"
        for _attempt in range(RATE_LIMIT_RETRIES + 1):
            if self.calls:
                self._sleep(SECONDS_BETWEEN_CALLS)
            self.calls += 1
            data = self._fetch(url)
            code = data.get("response_code", OK)
            if code != RATE_LIMITED:
                break
        else:
            raise OpenTDBError("The API kept saying the calls were too fast.")
        if code not in (OK, NO_RESULTS, TOKEN_EMPTY):
            raise OpenTDBError(f"The API refused {path} with response code {code}.")
        return data

    def token(self) -> str:
        """Start a session, so no question is handed out twice.

        Returns:
            str: The session token.
        """
        return str(self.call("api_token.php", command="request")["token"])

    def count(self, category: SourceCategory) -> int:
        """Ask how many verified questions a category has.

        Args:
            category (SourceCategory): The category.

        Returns:
            int: Its number of questions.
        """
        data = self.call("api_count.php", category=category.id)
        return int(data["category_question_count"]["total_question_count"])

    def questions(self, category: SourceCategory, token: str) -> tuple[list[dict[str, Any]], int]:
        """Download every question in a category, 50 at a time.

        Args:
            category (SourceCategory): The category.
            token (str): The session token from `token()`.

        Returns:
            tuple[list[dict[str, Any]], int]: The decoded questions,
                and how many the API said there were; fewer were
                downloaded if the API ran out early.
        """
        total = self.count(category)
        found: list[dict[str, Any]] = []
        while len(found) < total:
            data = self.call(
                "api.php",
                amount=min(MAX_PER_CALL, total - len(found)),
                category=category.id,
                encode="base64",
                token=token,
            )
            if not data.get("results"):
                break
            found.extend(decode(result) for result in data["results"])
        return found, total


def write_snapshot(
    category: SourceCategory, questions: list[dict[str, Any]], directory: Path, fetched_on: date
) -> Path:
    """Save one category's questions as a JSON snapshot file.

    The questions are sorted by their text, so downloading again
    gives a small, readable diff of what changed.

    Args:
        category (SourceCategory): The category.
        questions (list[dict[str, Any]]): Its decoded questions.
        directory (Path): Where to write the file.
        fetched_on (date): The day of the download, for the record.

    Returns:
        Path: The file written.
    """
    snapshot = {
        "source": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "licence": LICENCE_NAME,
        "licence_url": LICENCE_URL,
        "category": {"id": category.id, "name": category.name},
        "fetched_on": fetched_on.isoformat(),
        "questions": sorted(questions, key=lambda question: question["question"]),
    }
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{category.slug}.json"
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
