"""tools/release_notes.py: what goes on the release page, and which tags are refused."""

import pytest

from tools.release_notes import release_notes

LOG = """# LearnTrack 0.4

## 0.4.1 (not released yet)

Later

## 0.4.0 (2026-12-24)

### New
- See [ADR-26](../ADRs/ADR_26.md), [0.3](v0.3.md) and [site](https://example.test/a).

## 0.3.9 (2026-01-01)
Older
"""


def project(tmp_path, version):
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n', encoding="utf-8")
    (tmp_path / "docs" / "ChangeLogs").mkdir(parents=True)
    (tmp_path / "docs" / "ChangeLogs" / "v0.4.md").write_text(LOG, encoding="utf-8")
    return tmp_path


def test_notes_are_one_section_with_absolute_links(tmp_path):
    base = "https://github.com/o/r/blob/v0.4.0/docs"
    assert release_notes("v0.4.0", "o/r", project(tmp_path, "0.4.0")) == (
        f"### New\n- See [ADR-26]({base}/ADRs/ADR_26.md), [0.3]({base}/ChangeLogs/v0.3.md) and "
        "[site](https://example.test/a).\n")


@pytest.mark.parametrize(("tag", "version", "message"), [
    ("v0.5.0", "0.4.0", "pyproject.toml says 0.4.0"),
    ("v0.4.1", "0.4.1", "put the release date"),
    ("v0.4.2", "0.4.2", "no section"),
])
def test_a_wrong_tag_releases_nothing(tmp_path, tag, version, message):
    with pytest.raises(ValueError, match=message):
        release_notes(tag, "o/r", project(tmp_path, version))
