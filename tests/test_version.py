"""pyproject.toml is the only place that sets the LearnTrack version, and every version has a changelog."""

import re
import tomllib
from pathlib import Path

from backend.api.app import create_app
from backend.settings import Settings
from backend.version import VERSION

ROOT = Path(__file__).parents[1]


def test_the_version_comes_from_pyproject():
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION)
    assert create_app(Settings()).version == VERSION
    locked = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    assert next(p["version"] for p in locked if p["name"] == "learntrack") == VERSION, "run `uv lock`"


def test_the_current_version_has_a_changelog():
    folder, big = ROOT / "docs" / "ChangeLogs", VERSION.rpartition(".")[0]
    assert f"## {VERSION} (" in (folder / f"v{big}.md").read_text(encoding="utf-8")
    assert f"[{big}](v{big}.md)" in (folder / "README.md").read_text(encoding="utf-8")
