"""The AD-5 release conditions are each mapped to something that enforces them, and the map is true.

AD-5 in `docs/architecture/data-architecture.md` names six conditions that block a release. Until
the table in `skills/publish-release/SKILL.md` existed, nothing said which gate enforced which, and
one of the six had a gate of its own while the rest were enforced, partly enforced or not at all
without anyone being able to tell. The table maps each condition to the tests and gates that hold
it on every pull request and to the hand check a person runs at release time.

A table like that is a copy of two things, AD-5's wording and the names of tests, and a copy drifts.
So this makes it answerable to both: its conditions are AD-5's, word for word and in order, read
from AD-5 rather than restated here; every file it names exists; every test it names is defined
where it says; every condition names at least one test; and every hand check it cites is one the
runbook describes, with none described that no condition cites.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ARCHITECTURE = ROOT / "docs/architecture/data-architecture.md"
RUNBOOK = ROOT / "skills/publish-release/SKILL.md"
SECTION = "## What blocks a release (AD-5)"
HAND_CHECKS = "### The hand checks"
NO_HAND_CHECK = "none"


def _between(text: str, start: str, stop: str) -> str:
    """The text after the line `start`, up to the next line beginning with `stop`."""
    assert start in text, f"missing section {start!r}"
    body = text.split(start, 1)[1]
    match = re.search(rf"^{re.escape(stop)}", body, flags=re.M)
    return body[: match.start()] if match else body


def ad5_conditions() -> list[str]:
    """The six conditions, read from AD-5's own sentence."""
    section = _between(ARCHITECTURE.read_text(), "### AD-5:", "### ")
    match = re.search(r"it blocks on (.+?) \(R-", " ".join(section.split()))
    assert match, "AD-5 no longer states its blocking conditions as 'it blocks on ... (R-...)'"
    return [re.sub(r"^and ", "", part.strip()) for part in match.group(1).split(", ")]


def _section() -> str:
    return _between(RUNBOOK.read_text(), SECTION, "## ")


def table_rows() -> list[list[str]]:
    rows = []
    for line in _section().splitlines():
        if not line.startswith("|") or set(line) <= {"|", "-", " "}:
            continue
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    assert rows and rows[0][0] == "AD-5 condition", "the AD-5 table lost its header"
    return rows[1:]


def hand_checks() -> list[str]:
    """The names of the hand checks the runbook describes, as `- **Name.**` bullets."""
    body = _between(_section(), HAND_CHECKS, "### ")
    return re.findall(r"^- \*\*(.+?)\.\*\*", body, flags=re.M)


def references(cell: str) -> list[str]:
    """Every backticked repository path in a cell, with an optional `::test_name`."""
    return [ref for ref in re.findall(r"`([^`\s]+)`", cell)
            if ref.split("::")[0].startswith(("tests/", "build/", ".github/", "docs/", "skills/"))]


def _defined(path: Path, name: str) -> bool:
    tree = ast.parse(path.read_text())
    return any(isinstance(node, ast.FunctionDef) and node.name == name for node in tree.body)


def test_ad5_still_names_six_conditions():
    assert len(ad5_conditions()) == 6, ad5_conditions()


def test_the_table_lists_ad5s_conditions_in_its_words_and_order():
    assert [row[0] for row in table_rows()] == ad5_conditions()


@pytest.mark.parametrize("row", table_rows(), ids=lambda row: row[0])
def test_every_reference_resolves(row):
    problems = []
    for ref in references(row[1]):
        rel, _, name = ref.partition("::")
        path = ROOT / rel
        if not path.exists():
            problems.append(f"{ref}: no such path")
        elif name and not _defined(path, name):
            problems.append(f"{ref}: {rel} defines no top-level {name}")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("row", table_rows(), ids=lambda row: row[0])
def test_every_condition_names_a_test_that_holds_it(row):
    assert any(ref.startswith("tests/") for ref in references(row[1])), (
        f"{row[0]!r} names no test")


def test_every_hand_check_cited_is_described_and_every_one_described_is_cited():
    described = hand_checks()
    cited = {row[2] for row in table_rows()} - {NO_HAND_CHECK}
    assert len(described) == len(set(described)), f"a hand check is described twice: {described}"
    assert cited <= set(described), f"cited but not described: {sorted(cited - set(described))}"
    assert set(described) <= cited, f"described but cited by no condition: {sorted(set(described) - cited)}"


def test_the_architecture_points_at_the_table():
    section = _between(ARCHITECTURE.read_text(), "### AD-5:", "### ")
    assert RUNBOOK.relative_to(ROOT).as_posix() in section
    assert Path(__file__).relative_to(ROOT).as_posix() in section
