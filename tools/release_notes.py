"""Print the GitHub release notes for a tag, taken from docs/ChangeLogs (ADR-27).

    python tools/release_notes.py v0.4.0 ziembor/learntrack

Stops with a message when the tag, pyproject.toml and the changelog do not agree, so a wrong tag releases nothing.
"""

from __future__ import annotations

import posixpath
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "docs/ChangeLogs"


def release_notes(tag: str, repo: str, root: Path = ROOT) -> str:
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if tag != f"v{version}":
        raise ValueError(f"The tag is {tag}, but pyproject.toml says {version}.")
    name = f"{FOLDER}/v{version.rpartition('.')[0]}.md"
    text = (root / name).read_text(encoding="utf-8")
    found = re.search(rf"^## {re.escape(version)} \((.+?)\)\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if found is None:
        raise ValueError(f"{name} has no section for {version}.")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", found[1]):
        raise ValueError(f"{name}: put the release date in the heading of {version} instead of “{found[1]}”.")

    def absolute(link: re.Match[str]) -> str:
        """Relative links work in the repository but not on the release page."""
        if re.match(r"[a-z]+:|#", link[1]):
            return link[0]
        return f"](https://github.com/{repo}/blob/{tag}/{posixpath.normpath(posixpath.join(FOLDER, link[1]))})"

    return re.sub(r"\]\(([^)\s]+)\)", absolute, found[2]).strip() + "\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(release_notes(*sys.argv[1:3]), end="")
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
