"""Fixtures more than one test module uses."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest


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
