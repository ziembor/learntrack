"""Plain-language status for background jobs and notifications (ADR-17). Pure functions, no Streamlit."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

FINISHED = {"done", "dead"}


def job_status(job: dict[str, Any] | None) -> tuple[str, str]:
    """(icon colour, sentence) for an FX sync job."""
    if not job:
        return "gray", "Rates have not been refreshed from the ECB yet."
    status, result = job["status"], job.get("result") or {}
    when = _when(job.get("finished_at") or job.get("created_at"))
    if status == "done":
        note = result.get("note")
        return "green", (note or f"Refreshed {when}: ECB rates of {result.get('as_of', '?')}.")
    if status == "queued":
        return "blue", "Refresh queued. The background worker will fetch the rates."
    if status == "running":
        return "blue", "Fetching rates from the ECB…"
    if status == "failed":
        return "orange", (f"Refresh failed ({_short(job.get('last_error'))}); retrying automatically "
                          f"(attempt {job['attempts']} of {job['max_attempts']}).")
    return "red", f"Refresh gave up after {job['attempts']} attempts: {_short(job.get('last_error'))}."


def notification_age(n: dict[str, Any], today: date) -> str:
    due = n.get("due_date")
    if not due:
        return ""
    left = (date.fromisoformat(due) - today).days
    return "due today" if left == 0 else f"in {left} days" if left > 0 else f"{-left} days ago"


def _when(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        return f"{datetime.fromisoformat(iso):%d %b %Y, %H:%M} UTC"
    except ValueError:
        return iso


def _short(text: str | None, limit: int = 120) -> str:
    text = (text or "unknown error").strip().splitlines()[-1]
    return text if len(text) <= limit else text[: limit - 1] + "…"
