#!/usr/bin/env python3
"""Create GitHub milestones and issues from docs/backlog.md.

Each epic becomes a milestone (with the epic's *Target* date as its due
date) and each task becomes an issue in that milestone. Issues whose
title already exists are skipped, so the script is safe to run again
after editing the backlog. With --project, new issues are added to that
GitHub project and given a Status: "Backlog" by default, or "Ready" for
the task IDs passed to --ready.

Usage (from the repository root):
    python3 scripts/create_issues.py --dry-run
    python3 scripts/create_issues.py --project Brainpint --ready BP-001

Requires the GitHub CLI (`gh`), signed in. Adding issues to a project
also needs the project scope: `gh auth refresh -s project`.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

BACKLOG = Path(__file__).resolve().parent.parent / "docs" / "backlog.md"

EPIC_RE = re.compile(r"^## (Epic \d+: .+)$")
TARGET_RE = re.compile(r"^\*Target:\* (\d{4}-\d{2}-\d{2})$")
TASK_RE = re.compile(r"^- \[[ x]\] \*\*(BP-\d+) (.+?)\.\*\* (.+)$")
DETAIL_RE = re.compile(r"^\s+- (.+)$")
DONE_RE = re.compile(r"^\s+\*Done when:\* (.+)$")


@dataclass
class Task:
    """One backlog task, as read from docs/backlog.md.

    Attributes:
        key (str): The task ID, for example "BP-001".
        name (str): The task's short name, for example "Project setup".
        description (str): The text after the name on the task's line.
        epic (str): The epic heading the task sits under, which is also
            its milestone title.
        details (list[str]): The task's indented bullet points, if any.
        done_when (str): The text of its "Done when" line.
    """

    key: str
    name: str
    description: str
    epic: str
    details: list[str] = field(default_factory=list)
    done_when: str = ""

    @property
    def title(self) -> str:
        """The issue title, for example "BP-001 Project setup".

        Returns:
            str: The task ID and name.
        """
        return f"{self.key} {self.name}"

    @property
    def body(self) -> str:
        """The issue description, in GitHub Markdown.

        Returns:
            str: The task text, its details as a checklist, its "Done
                when" line and the epic it belongs to.
        """
        parts = [self.description]
        if self.details:
            parts.append("\n".join(f"- [ ] {detail}" for detail in self.details))
        parts.append(f"**Done when:** {self.done_when}")
        parts.append(f"_{self.epic}. Source: `docs/backlog.md`._")
        return "\n\n".join(parts)


def parse_backlog(text: str) -> tuple[list[Task], dict[str, str]]:
    """Read every epic, its target date and its tasks from the backlog.

    Args:
        text (str): The contents of docs/backlog.md.

    Returns:
        tuple[list[Task], dict[str, str]]: The tasks in backlog order,
            and each epic's target date ("YYYY-MM-DD") by epic title.

    Raises:
        SystemExit: If a task sits outside an epic or has no "Done
            when" line.
    """
    tasks: list[Task] = []
    targets: dict[str, str] = {}
    epic = ""
    for line in text.splitlines():
        if match := EPIC_RE.match(line):
            epic = match.group(1)
        elif (match := TARGET_RE.match(line)) and epic:
            targets[epic] = match.group(1)
        elif match := TASK_RE.match(line):
            if not epic:
                sys.exit(f"Task outside an epic: {line}")
            key, name, description = match.groups()
            tasks.append(Task(key, name, description, epic))
        elif (match := DONE_RE.match(line)) and tasks:
            tasks[-1].done_when = match.group(1)
        elif (match := DETAIL_RE.match(line)) and tasks and not tasks[-1].done_when:
            tasks[-1].details.append(match.group(1))
    missing = [t.key for t in tasks if not t.done_when]
    if missing:
        sys.exit(f"Tasks without a 'Done when' line: {', '.join(missing)}")
    return tasks, targets


def gh(*args: str) -> str:
    """Run a GitHub CLI command and return what it printed.

    Args:
        *args (str): The arguments after `gh`, for example "issue",
            "list".

    Returns:
        str: The command's standard output.

    Raises:
        SystemExit: If the command fails, with its error output.
    """
    result = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        sys.exit(f"gh {' '.join(args)} failed:\n{result.stderr.strip()}")
    return result.stdout


def existing_milestones() -> set[str]:
    """List the titles of all milestones already in the repository.

    Returns:
        set[str]: Milestone titles, open or closed.
    """
    output = gh(
        "api",
        "--paginate",
        "repos/{owner}/{repo}/milestones?state=all",
        "--jq",
        ".[].title",
    )
    return set(output.splitlines())


def existing_issue_titles() -> set[str]:
    """List the titles of all issues already in the repository.

    Returns:
        set[str]: Issue titles, open or closed.
    """
    output = gh("issue", "list", "--state", "all", "--limit", "1000", "--json", "title")
    return {issue["title"] for issue in json.loads(output)}


@dataclass
class Board:
    """The IDs needed to add issues to a GitHub project and set Status.

    Attributes:
        number (str): The project's number, as `gh project` takes it.
        project_id (str): The project's node ID.
        status_field_id (str): The node ID of its Status field.
        status_options (dict[str, str]): Each Status option's ID, by
            option name (for example "Backlog").
    """

    number: str
    project_id: str
    status_field_id: str
    status_options: dict[str, str]


def find_board(title: str) -> Board:
    """Look up the user's GitHub project and its Status field.

    Args:
        title (str): The project's title, for example "Brainpint".

    Returns:
        Board: The IDs needed to add items and set their Status.

    Raises:
        SystemExit: If there is no project with that title, or it has
            no Status field.
    """
    output = gh("project", "list", "--owner", "@me", "--format", "json")
    project = next((p for p in json.loads(output)["projects"] if p["title"] == title), None)
    if project is None:
        sys.exit(f"No GitHub project titled {title!r}")
    number = str(project["number"])
    fields = json.loads(gh("project", "field-list", number, "--owner", "@me", "--format", "json"))
    status = next((f for f in fields["fields"] if f["name"] == "Status"), None)
    if status is None:
        sys.exit(f"Project {title!r} has no Status field")
    options = {option["name"]: option["id"] for option in status["options"]}
    return Board(number, project["id"], status["id"], options)


def add_to_board(board: Board, url: str, status: str) -> None:
    """Add an issue to the project and set its Status column.

    Args:
        board (Board): The project to add the issue to.
        url (str): The issue's URL, as `gh issue create` prints it.
        status (str): The Status option to set, for example "Backlog".
    """
    item = json.loads(
        gh("project", "item-add", board.number, "--owner", "@me", "--url", url, "--format", "json")
    )
    gh(
        "project",
        "item-edit",
        "--id",
        item["id"],
        "--project-id",
        board.project_id,
        "--field-id",
        board.status_field_id,
        "--single-select-option-id",
        board.status_options[status],
    )


def main() -> None:
    """Preview, or create, the milestones and issues from the backlog.

    Reads the options from the command line: --dry-run prints what
    would be created, --project adds new issues to a project, and
    --ready lists the task IDs to put in Ready instead of Backlog.

    Raises:
        SystemExit: If --ready names a task that isn't in the backlog,
            or a `gh` command fails.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--project", help="GitHub project title to add new issues to")
    parser.add_argument(
        "--ready", nargs="*", default=[], help="task IDs to put in Ready instead of Backlog"
    )
    parser.add_argument("--dry-run", action="store_true", help="print what would be created")
    args = parser.parse_args()

    tasks, targets = parse_backlog(BACKLOG.read_text(encoding="utf-8"))
    epics = list(dict.fromkeys(t.epic for t in tasks))
    ready = set(args.ready)
    unknown = ready - {t.key for t in tasks}
    if unknown:
        sys.exit(f"Unknown task IDs for --ready: {', '.join(sorted(unknown))}")

    if args.dry_run:
        for epic in epics:
            print(f"\nMilestone: {epic} (due {targets.get(epic, 'no date')})")
            for task in (t for t in tasks if t.epic == epic):
                status = "Ready" if task.key in ready else "Backlog"
                print(f"  - {task.title} [{status}]")
        print(f"\n{len(epics)} milestones, {len(tasks)} issues. Nothing was created.")
        return

    board = find_board(args.project) if args.project else None

    milestones = existing_milestones()
    for epic in epics:
        if epic in milestones:
            continue
        command = ["api", "repos/{owner}/{repo}/milestones", "-f", f"title={epic}"]
        if epic in targets:
            command += ["-f", f"due_on={targets[epic]}T12:00:00Z"]
        gh(*command)
        print(f"Created milestone: {epic}")

    titles = existing_issue_titles()
    created = 0
    for task in tasks:
        if task.title in titles:
            print(f"Skipped (already exists): {task.title}")
            continue
        url = gh(
            "issue",
            "create",
            "--title",
            task.title,
            "--body",
            task.body,
            "--milestone",
            task.epic,
        ).strip()
        if board:
            add_to_board(board, url, "Ready" if task.key in ready else "Backlog")
        print(f"Created: {task.title} -> {url}")
        created += 1
        # Stay clear of GitHub's limits on creating content quickly.
        time.sleep(1)

    print(f"\nDone: {created} issues created.")


if __name__ == "__main__":
    main()
