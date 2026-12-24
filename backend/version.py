"""The LearnTrack version. Its only source is `version` in pyproject.toml; change it there, then run `uv lock`.

Read from the file, not from the installed package's metadata, which keeps the old number until the next `uv sync`.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

_PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"  # also copied into the container image

VERSION: str = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]
