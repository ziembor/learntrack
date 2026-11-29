# ADR-12: Python ≥3.13 with uv and an installable package

| Field | Value |
|---|---|
| Status | Accepted. The dependency list is **superseded by [ADR-15](ADR_15_Phase_2_FastAPI_And_PostgreSQL.md)**; the Python version and packaging decisions still stand. |
| Date | 2026-11-29 |
| Deciders | Claude, during implementation, within the approved plan |
| Related | NFR-4 (Python 3.13, Streamlit ≥1.42); **changes ADR-01** (dependency list) |

## Context
NFR-4 specifies Python 3.13. The development machine has Python 3.15.2 and uv 0.13.9. Streamlit runs `app_ui/main.py` with only `app_ui/` on `sys.path`, so `import backend…` would fail without packaging.

## Discussion
- **Python version:** use `requires-python = ">=3.13"`. This honours the spec floor without forcing an older interpreter locally. The containers in phase 6 should pin 3.13 as the spec says.
- **Import path:** the options were a `sys.path` hack in `main.py`, or **packaging the repo** with hatchling (`packages = ["backend", "app_ui"]`) so that `uv sync` installs it in editable mode. Packaging was chosen.
- **Dependencies:** ADR-01 listed pydantic v2. It is not needed until FastAPI arrives (phase 2), so M1 depends on streamlit ≥1.42, plotly and pandas, with pytest as a dev dependency. Installed versions: streamlit 1.67.0, plotly 7.2.0, pandas 3.1.1.

## Decision
The project uses `pyproject.toml` with uv. Run it with `uv sync`, `uv run pytest` and `uv run streamlit run app_ui/main.py`.

## Consequences
- Positive: one command sets up the environment, and imports work from both tests and Streamlit.
- Negative: the local interpreter (3.15) is newer than the target (3.13), so a CI job should test on 3.13.
