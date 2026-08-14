"""Tests that a fresh clone can run migrations.

``alembic.ini`` was gitignored and untracked, so ``uv run alembic upgrade
head`` -- the command README.md and docs/DEPLOYMENT.md tell contributors to
run -- failed on a clean checkout with "No 'script_location' key found in
configuration". These assertions are about repo shape, not runtime.
"""

from __future__ import annotations

import configparser
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = REPO_ROOT / "alembic.ini"


def _config() -> configparser.ConfigParser:
    parser = configparser.ConfigParser()
    parser.read(ALEMBIC_INI, encoding="utf-8")
    return parser


def test_alembic_ini_is_present() -> None:
    assert ALEMBIC_INI.is_file()


def test_alembic_ini_is_tracked_not_ignored() -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", "alembic.ini"],
        cwd=REPO_ROOT,
        capture_output=True,
    )
    assert ignored.returncode != 0, "alembic.ini is gitignored; a fresh clone won't have it"


def test_script_location_resolves_to_the_migrations_tree() -> None:
    script_location = _config().get("alembic", "script_location")
    resolved = REPO_ROOT / script_location
    assert resolved.is_dir()
    assert (resolved / "env.py").is_file()
    assert (resolved / "versions").is_dir()


def test_no_database_url_is_committed() -> None:
    """Credentials come from migrations/env.py, never from the ini."""
    assert not _config().has_option("alembic", "sqlalchemy.url")
