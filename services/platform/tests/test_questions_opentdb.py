"""Tests for downloading the Open Trivia Database snapshot.

No test touches the network: the client is given a fake `fetch` that
answers from a list, and a `sleep` that only records the wait.
"""

import base64
import io
import json
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from django.core.management import call_command

from brainpint_platform.questions import opentdb
from brainpint_platform.questions.management.commands import fetch_opentdb

SPORTS = opentdb.CATEGORIES[0]


class FakeApi:
    """Answers the client's calls from a list, recording each URL.

    Attributes:
        answers (list[dict[str, Any]]): What to answer, in order.
        urls (list[str]): Every URL asked for.
        waits (list[float]): Every wait the client made.
    """

    def __init__(self, *answers: dict[str, Any]) -> None:
        """Queue the answers.

        Args:
            *answers (dict[str, Any]): The JSON answers, in order.
        """
        self.answers = list(answers)
        self.urls: list[str] = []
        self.waits: list[float] = []

    def fetch(self, url: str) -> dict[str, Any]:
        """Answer one call with the next queued answer.

        Args:
            url (str): The URL asked for.

        Returns:
            dict[str, Any]: The next answer.
        """
        self.urls.append(url)
        return self.answers.pop(0)

    def client(self) -> opentdb.Client:
        """Make a client that uses this fake.

        Returns:
            opentdb.Client: A client that never waits for real.
        """
        return opentdb.Client(fetch=self.fetch, sleep=self.waits.append)

    def params(self, index: int) -> dict[str, str]:
        """Read the query string of one recorded call.

        Args:
            index (int): Which call, from 0.

        Returns:
            dict[str, str]: Its parameters.
        """
        query = urllib.parse.urlsplit(self.urls[index]).query
        return dict(urllib.parse.parse_qsl(query))


def b64(text: str) -> str:
    """Encode a text the way the API sends it.

    Args:
        text (str): Plain text.

    Returns:
        str: The text in base64.
    """
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def api_question(question: str) -> dict[str, Any]:
    """Build a multiple choice question as the API sends it.

    Args:
        question (str): The question text.

    Returns:
        dict[str, Any]: The question with every text in base64.
    """
    return {
        "type": b64("multiple"),
        "difficulty": b64("easy"),
        "category": b64("Sports"),
        "question": b64(question),
        "correct_answer": b64("Right"),
        "incorrect_answers": [b64("Wrong 1"), b64("Wrong 2"), b64("Wrong 3")],
    }


def page(*questions: str) -> dict[str, Any]:
    """Build one successful page of questions.

    Args:
        *questions (str): The questions' texts.

    Returns:
        dict[str, Any]: The API's answer.
    """
    return {"response_code": 0, "results": [api_question(text) for text in questions]}


def count(total: int) -> dict[str, Any]:
    """Build the API's answer to a question count.

    Args:
        total (int): The number of questions.

    Returns:
        dict[str, Any]: The answer, as `api_count.php` gives it.
    """
    return {"category_id": 21, "category_question_count": {"total_question_count": total}}


def test_decode_turns_base64_into_plain_text() -> None:
    """Quotes, ampersands and accents come through as written."""
    raw = api_question('Who won "Le Tour" & when? Café')

    assert opentdb.decode(raw) == {
        "type": "multiple",
        "difficulty": "easy",
        "question": 'Who won "Le Tour" & when? Café',
        "correct_answer": "Right",
        "incorrect_answers": ["Wrong 1", "Wrong 2", "Wrong 3"],
    }


def test_fetch_json_opens_only_the_apis_address() -> None:
    """A file: or other site's address is refused before opening."""
    with pytest.raises(opentdb.OpenTDBError, match="Not an OpenTDB address"):
        opentdb.fetch_json("file:///etc/passwd")


def test_fetch_json_sends_a_generic_user_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    """The request names the tool, not who runs it, and has a timeout.

    Args:
        monkeypatch (pytest.MonkeyPatch): Replaces `urlopen`.
    """
    seen: dict[str, Any] = {}

    def urlopen(request: urllib.request.Request, timeout: float) -> io.BytesIO:
        """Record the request and answer with a little JSON.

        Args:
            request (urllib.request.Request): The request to open.
            timeout (float): Seconds to wait for an answer.

        Returns:
            io.BytesIO: The answer's body.
        """
        seen.update(agent=request.get_header("User-agent"), timeout=timeout)
        return io.BytesIO(b'{"response_code": 0}')

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)

    assert opentdb.fetch_json(f"{opentdb.BASE_URL}/api.php?amount=1") == {"response_code": 0}
    assert seen == {"agent": opentdb.USER_AGENT, "timeout": 30}


def test_the_client_waits_between_calls_but_not_before_the_first() -> None:
    """Calls are spaced out to respect the API's rate limit."""
    api = FakeApi({"response_code": 0, "token": "abc"}, count(3))
    client = api.client()

    assert client.token() == "abc"
    assert client.count(SPORTS) == 3
    assert api.waits == [opentdb.SECONDS_BETWEEN_CALLS]
    assert api.params(1) == {"category": "21"}


def test_the_client_waits_and_retries_when_told_it_is_too_fast() -> None:
    """Response code 5 means wait and ask again."""
    api = FakeApi({"response_code": 5}, {"response_code": 5}, count(7))

    assert api.client().count(SPORTS) == 7
    assert len(api.urls) == 3


def test_the_client_gives_up_when_it_stays_too_fast() -> None:
    """After a few retries, the rate limit is an error."""
    api = FakeApi(*[{"response_code": 5}] * (opentdb.RATE_LIMIT_RETRIES + 1))

    with pytest.raises(opentdb.OpenTDBError, match="too fast"):
        api.client().count(SPORTS)


@pytest.mark.parametrize("code", [2, 3, 99])
def test_the_client_stops_on_a_refusal(code: int) -> None:
    """Invalid parameters, a lost token or an unknown code are errors.

    Args:
        code (int): The response code the API sends.
    """
    api = FakeApi({"response_code": code})

    with pytest.raises(opentdb.OpenTDBError, match=f"response code {code}"):
        api.client().token()


def test_questions_are_paged_fifty_at_a_time() -> None:
    """53 questions take a page of 50 and a page of 3."""
    api = FakeApi(
        count(53),
        page(*(f"Q{number}" for number in range(50))),
        page("Q50", "Q51", "Q52"),
    )

    questions, total = api.client().questions(SPORTS, "abc")

    assert (len(questions), total) == (53, 53)
    assert questions[-1]["question"] == "Q52"
    assert api.params(1) == {"amount": "50", "category": "21", "encode": "base64", "token": "abc"}
    assert api.params(2)["amount"] == "3"


def test_questions_stop_when_the_api_runs_out_early() -> None:
    """A used-up token (code 4) ends the category without an error."""
    api = FakeApi(count(60), page("Q1", "Q2"), {"response_code": 4, "results": []})

    questions, total = api.client().questions(SPORTS, "abc")

    assert (len(questions), total) == (2, 60)


def test_a_snapshot_is_sorted_and_records_its_source(tmp_path: Path) -> None:
    """The file is readable JSON, sorted by question, with the credit.

    Args:
        tmp_path (Path): A temporary folder.
    """
    questions = [opentdb.decode(api_question(text)) for text in ("Zebra?", "Apple?")]

    path = opentdb.write_snapshot(SPORTS, questions, tmp_path / "out", date(2026, 12, 9))

    snapshot = json.loads(path.read_text(encoding="utf-8"))
    assert path.name == "sports.json"
    assert path.read_text(encoding="utf-8").endswith("}\n")
    assert [question["question"] for question in snapshot["questions"]] == ["Apple?", "Zebra?"]
    assert snapshot["licence"] == "CC BY-SA 4.0"
    assert snapshot["fetched_on"] == "2026-12-09"
    assert snapshot["category"] == {"id": 21, "name": "Sports"}


def test_the_fetch_command_writes_a_file_per_category(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Every category is saved, and a short one is reported.

    Args:
        monkeypatch (pytest.MonkeyPatch): Swaps in a fake client.
        tmp_path (Path): A temporary folder for the files.
    """
    answers: list[dict[str, Any]] = [{"response_code": 0, "token": "abc"}]
    for category in opentdb.CATEGORIES:
        answers += [count(2), page(f"{category.slug} 1", f"{category.slug} 2")]
    # The last category is listed with 3 questions but sends only 2.
    answers[-2] = count(3)
    answers.append({"response_code": 4, "results": []})
    api = FakeApi(*answers)
    monkeypatch.setattr(fetch_opentdb.Command, "client", api.client())
    out = io.StringIO()

    call_command("fetch_opentdb", output_dir=tmp_path, stdout=out)

    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(
        f"{category.slug}.json" for category in opentdb.CATEGORIES
    )
    assert "Sports: 2 questions to sports.json" in out.getvalue()
    assert "(the API listed 3)" in out.getvalue()
