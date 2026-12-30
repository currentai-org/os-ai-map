"""Nothing publishes without a person unless its kind is on, the stop switch is clear and both were read."""
from __future__ import annotations

import pytest

from build.auto_publish import ROOT, load_config, main, refusals
from build.review_queue import load_rulings

ON = {"stop_label": "halt", "kinds": {"recheck": {"automatic": True}, "product": {"automatic": False}}}


def api_with(*issues: dict, closer: str = "User"):
    def api(method, path, body):
        assert method == "GET"
        if path.startswith("issues?"):
            assert "labels=halt" in path and "state=all" in path
            page = int(path.rsplit("page=", 1)[1])
            return list(issues)[(page - 1) * 100:page * 100]
        return {"closed_by": {"type": closer}}
    return api


def issue(number: int, state: str) -> dict:
    return {"number": number, "title": "Stopped", "state": state}


def test_a_kind_that_is_on_may_publish_when_nothing_stops_it():
    assert refusals("recheck", ON, api_with()) == []
    assert refusals("recheck", ON, api_with(issue(1, "closed"))) == []


@pytest.mark.parametrize("kind", ["product", "unheard-of"])
def test_a_kind_that_is_off_or_unknown_is_refused(kind):
    assert refusals(kind, ON, api_with())


def test_an_open_stop_refuses_every_kind():
    assert "#7" in refusals("recheck", ON, api_with(issue(7, "open")))[0]


def test_a_stop_closed_by_a_bot_still_stops():
    assert refusals("recheck", ON, api_with(issue(7, "closed"), closer="Bot"))


def test_a_stop_behind_a_full_page_of_old_ones_is_found():
    issues = [issue(n, "closed") for n in range(100)] + [issue(500, "open")]
    assert "#500" in refusals("recheck", ON, api_with(*issues))[0]


@pytest.mark.parametrize("answer", [OSError("rate limited"), {"message": "Not Found"}, [{"number": 1}]])
def test_an_unreadable_stop_switch_refuses(answer):
    def api(*_):
        if isinstance(answer, Exception):
            raise answer
        return answer
    assert "could not read" in refusals("recheck", ON, api)[0]


def test_a_stop_filed_without_its_label_is_reported_as_not_filed():
    """GitHub drops labels without an error when the token may not set them."""
    def api(*_):
        return {"number": 9, "labels": [], "html_url": "u"}
    assert main(["stop", "--reason", "r"], api=api) == 2


def test_filing_a_stop_sends_the_label_the_check_looks_for():
    sent = {}

    def api(method, path, body):
        sent.update(body)
        return {"number": 9, "labels": [{"name": name} for name in body["labels"]], "html_url": "u"}
    assert main(["stop", "--reason", "3 of 20 were wrong"], api=api) == 0
    assert sent["labels"] == [load_config()["stop_label"]]
    assert "3 of 20 were wrong" in sent["body"]


def test_every_kind_that_is_on_names_a_ruling_in_force():
    in_force = {ruling["id"] for ruling in load_rulings(ROOT) if ruling["status"] == "in-force"}
    unapproved = [kind for kind, entry in load_config()["kinds"].items()
                  if entry["automatic"] is not False and entry.get("ruling") not in in_force]
    assert not unapproved, f"switched on without a ruling in docs/rulings/log.yaml: {unapproved}"
