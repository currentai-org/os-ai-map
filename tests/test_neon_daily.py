"""The daily Neon publish: what it may touch, what it loads, and how a missed day is noticed.

The publish itself runs here against a real Postgres, because the promise that matters on a shared
instance, that nothing outside the map's own schemas changes, is one string tests cannot make.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from build import neon_status
from build.publish_neon import DEFAULT_SCHEMA, plan, publish

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github/workflows"
MAIN = "github.ref == 'refs/heads/main'"


def workflow(name: str) -> dict:
    doc = yaml.safe_load((WORKFLOWS / f"{name}.yml").read_text())
    doc["on"] = doc.pop(True)  # YAML 1.1 reads `on` as a boolean
    return doc


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


# --- the workflows ---------------------------------------------------------------------


def test_the_daily_load_waits_in_the_same_queue_as_the_post_merge_load():
    """Both loads build in one staging schema, so they must never overlap."""
    group = workflow("neon-daily")["concurrency"]
    assert group == {"group": "registry-neon-publish", "cancel-in-progress": False}
    assert "'registry-neon-publish'" in workflow("registry")["concurrency"]["group"]


def test_the_daily_load_reads_main_as_it_is_when_the_run_starts():
    """A scheduled run is pinned to the commit it was queued for. One that waited behind a newer
    load would otherwise put the older payload back."""
    steps = workflow("neon-daily")["jobs"]["publish"]["steps"]
    checkout = next(i for i, s in enumerate(steps) if s.get("uses", "").startswith("actions/checkout"))
    assert steps[checkout]["with"]["ref"] == "main"
    waits = next(i for i, s in enumerate(steps) if "regenerate.yml" in s.get("run", ""))
    assert waits < checkout, "a payload checked out before the wait is the one being replaced"


@pytest.mark.parametrize(
    ("newest", "loads"),
    [
        ({"status": "completed", "conclusion": "success"}, True),
        ({"status": "completed", "conclusion": "failure"}, False),
        ({"status": "completed", "conclusion": "cancelled"}, False),
        ({"status": "in_progress", "conclusion": ""}, False),
        (None, False),
    ],
)
def test_a_payload_whose_regeneration_did_not_succeed_is_not_loaded(newest, loads, tmp_path):
    """After a failed regeneration main holds new sources beside the old payload. Loading it would
    put today's date on a stale map, or a mismatched one live (#811)."""
    steps = workflow("neon-daily")["jobs"]["publish"]["steps"]
    guard = next(i for i, s in enumerate(steps) if s.get("name", "").startswith("Refuse a payload"))
    checkout = next(i for i, s in enumerate(steps) if s.get("uses", "").startswith("actions/checkout"))
    load = next(i for i, s in enumerate(steps) if "build.publish_neon" in s.get("run", ""))
    assert checkout < guard < load

    # A `gh` that answers with this run list, filtered through the step's own --jq.
    (tmp_path / "runs.json").write_text(json.dumps([newest] if newest else []))
    gh = tmp_path / "gh"
    gh.write_text(f'#!/bin/bash\nexec jq -r "${{@: -1}}" "{tmp_path}/runs.json"\n')
    gh.chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "GITHUB_REPOSITORY": "owner/repo"}
    ran = subprocess.run(
        ["bash", "-e", "-c", steps[guard]["run"]], env=env, capture_output=True, text=True, check=False
    )
    assert (ran.returncode == 0) is loads, ran.stderr
    assert loads or "Not loading it" in ran.stderr


@pytest.mark.parametrize(("name", "job"), [("neon-daily", "publish"), ("neon-freshness", "check")])
def test_the_neon_secret_is_only_reachable_from_main(name: str, job: str):
    doc = workflow(name)
    assert set(doc["on"]) == {"schedule", "workflow_dispatch"}
    assert list(doc["jobs"]) == [job]
    assert doc["jobs"][job]["if"] == MAIN


# --- a missed day ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("newest", "now", "missed"),
    [
        ("2026-12-29T03:20", "2026-12-29T20:17", False),
        ("2026-12-29T13:05", "2026-12-29T20:17", False),  # the publish itself started late
        ("2026-12-28T23:50", "2026-12-29T20:17", True),  # under a day old, but no publish today
        ("2026-12-28T03:20", "2026-12-29T20:17", True),
        ("2026-12-29T03:20", "2026-12-30T04:00", False),  # the check ran past midnight
        ("2026-12-28T03:20", "2026-12-30T04:00", True),
    ],
)
def test_a_day_without_a_publish_is_missed_and_a_late_run_is_not(newest, now, missed):
    assert bool(neon_status.missed_day(at(newest), at(now))) is missed


def test_an_empty_run_log_is_a_missed_day():
    assert neon_status.missed_day(None, at("2026-12-29T20:17"))


# --- against a real Postgres -----------------------------------------------------------


def _postgres_bin() -> Path | None:
    found = shutil.which("initdb")
    if found:
        return Path(found).parent
    versions = sorted(Path("/usr/lib/postgresql").glob("*/bin/initdb"))
    return versions[-1].parent if versions else None


@pytest.fixture(scope="module")
def dsn():
    """A throwaway server on a socket in a temporary directory."""
    binaries = _postgres_bin()
    if binaries is None:
        if os.environ.get("CI"):
            pytest.fail("no Postgres on the CI runner, so the shared-instance promise is untested")
        pytest.skip("no local Postgres binaries")
    # Postgres refuses to run as root, which is what a container usually is.
    as_user = ["runuser", "-u", "nobody", "--"] if os.geteuid() == 0 else []
    # A short path: a Unix socket's is capped near 100 characters.
    home = Path(tempfile.mkdtemp(prefix="pg", dir="/tmp"))
    if as_user:
        shutil.chown(home, "nobody")
    data = home / "data"

    def run(*args: str) -> None:
        subprocess.run([*as_user, *args], check=True, capture_output=True, cwd="/", timeout=120)

    try:
        run(str(binaries / "initdb"), "-D", str(data), "-U", "owner", "-A", "trust", "-E", "UTF8")
        run(
            str(binaries / "pg_ctl"), "-D", str(data), "-w", "-l", str(home / "log"),
            "-o", f"-k {home} -c listen_addresses=''", "start",
        )
        try:
            yield f"host={home} user=owner dbname=postgres sslmode=disable"
        finally:
            run(str(binaries / "pg_ctl"), "-D", str(data), "-m", "immediate", "stop")
    finally:
        shutil.rmtree(home, ignore_errors=True)


STAND_INS = """
CREATE SCHEMA osai_v0;
CREATE TYPE osai_v0.artifact_type AS ENUM ('repo', 'package');
CREATE TABLE osai_v0.artifacts (id BIGINT PRIMARY KEY, kind osai_v0.artifact_type NOT NULL);
CREATE TABLE osai_v0.signals (artifact_id BIGINT REFERENCES osai_v0.artifacts, value INT);
CREATE VIEW osai_v0.repos AS SELECT id FROM osai_v0.artifacts WHERE kind = 'repo';
INSERT INTO osai_v0.artifacts VALUES (1, 'repo'), (2, 'package');
INSERT INTO osai_v0.signals VALUES (1, 10), (2, 20);
CREATE SCHEMA payload;
CREATE TABLE payload.pages (id INT PRIMARY KEY);
INSERT INTO payload.pages VALUES (7);
"""

# Everything outside the map's schemas: each relation and type with its OID, so an object dropped
# and recreated under the same name still shows, and each relation's storage and grants.
OUTSIDE = """
SELECT 'relation', n.nspname, c.relname, c.oid::bigint, c.relfilenode::bigint, c.relacl::text
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname NOT LIKE 'os-ai-map%' AND n.nspname NOT LIKE 'pg\\_%'
UNION ALL
SELECT 'type', n.nspname, t.typname, t.oid::bigint, 0, NULL
FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
WHERE n.nspname NOT LIKE 'os-ai-map%' AND n.nspname NOT LIKE 'pg\\_%'
ORDER BY 1, 2, 3
"""
ROWS = (
    "SELECT * FROM osai_v0.artifacts ORDER BY 1",
    "SELECT * FROM osai_v0.signals ORDER BY 1",
    "SELECT * FROM osai_v0.repos",
    "SELECT * FROM payload.pages",
)


def test_publishing_day_after_day_leaves_every_other_schema_untouched(dsn, tmp_path):
    """Three loads: the first has nothing to swap out, the second moves a live schema aside, and the
    third is the first to drop one."""
    import psycopg

    plans, missing = plan(tmp_path)
    assert not missing
    with psycopg.connect(dsn, autocommit=True) as db:
        db.execute(STAND_INS)

        def outside():
            return db.execute(OUTSIDE).fetchall(), [db.execute(q).fetchall() for q in ROWS]

        before = outside()
        assert any(row[1:3] == ("osai_v0", "artifacts") for row in before[0])
        served = []
        for _ in range(3):
            record = publish(dsn, plans, DEFAULT_SCHEMA, None)
            assert outside() == before
            run_id, published = db.execute(
                f'SELECT run_id, published_at FROM "{DEFAULT_SCHEMA}".publish_runs'
            ).fetchone()
            assert run_id == record["run_id"]
            assert neon_status.newest_publish(dsn, DEFAULT_SCHEMA) == published
            served.append(published)
        # The same payload each time, and the publish date still moves.
        assert served == sorted(set(served))


def test_a_load_that_fails_leaves_the_last_good_map_live(dsn, tmp_path):
    import psycopg

    plans, _ = plan(tmp_path)
    good = publish(dsn, plans, DEFAULT_SCHEMA, None)
    broken = plans[-1].path
    broken.write_text(broken.read_text() + "one,stray,row,too,many,columns,for,this,table\n")
    with pytest.raises(psycopg.Error):
        publish(dsn, plans, DEFAULT_SCHEMA, None)
    with psycopg.connect(dsn) as db:
        live = db.execute(f'SELECT run_id FROM "{DEFAULT_SCHEMA}".publish_runs').fetchall()
        products = db.execute(f'SELECT count(*) FROM "{DEFAULT_SCHEMA}".products').fetchone()[0]
    assert live == [(good["run_id"],)]
    assert products == good["row_counts"]["products"]
