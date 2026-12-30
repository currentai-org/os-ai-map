"""The workflows that push to main do it with the bot's token, and their pushes start nothing.

A push with an App token starts workflows, unlike one with GITHUB_TOKEN. Without `[skip ci]`,
`regenerate` would start itself, and `registry` would republish OSO after every regeneration.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
PUSHERS = {"regenerate.yml": "regenerate", "long-tail-sync.yml": "sync"}


@pytest.mark.parametrize("name,job", PUSHERS.items())
def test_a_push_to_main_uses_the_bots_token_and_starts_no_workflow(name, job):
    doc = yaml.safe_load((WORKFLOWS / name).read_text())
    assert doc["permissions"]["contents"] == "read"
    assert doc["jobs"][job]["environment"] == "map-bot"
    steps = doc["jobs"][job]["steps"]
    checkout = next(s for s in steps if s.get("uses", "").startswith("actions/checkout"))
    assert checkout["with"]["persist-credentials"] is False
    minted = next(i for i, s in enumerate(steps) if s.get("id") == "bot")
    pushed = [i for i, s in enumerate(steps) if "git push" in s.get("run", "")]
    assert steps[minted + 1]["run"] == "gh auth setup-git"
    assert pushed == [minted + 2], "nothing else runs once the token exists"
    step = steps[pushed[0]]
    assert "steps.bot.outputs.token" in step["env"]["GH_TOKEN"]
    assert step["run"].count("git commit") == step["run"].count('-m "[skip ci]"') == 1
