"""Expiry alert rules (ADR-17): pure functions, no I/O."""

from __future__ import annotations

from datetime import date

THRESHOLDS = (90, 60, 30)


def alert_threshold(expires: date | None, today: date, thresholds: tuple[int, ...] = THRESHOLDS) -> int | None:
    """The smallest threshold already reached, or None.

    A credential first seen 20 days before expiry gets only the 30-day alert, not three at once;
    an expired one gets none (the dashboard shows it as expired).
    """
    if expires is None:
        return None
    left = (expires - today).days
    if left < 0:
        return None
    reached = [t for t in thresholds if left <= t]
    return min(reached) if reached else None


def alert_text(name: str, cert_id: str, expires: date, today: date) -> tuple[str, str]:
    left = (expires - today).days
    when = "today" if left == 0 else "tomorrow" if left == 1 else f"in {left} days"
    return (f"{cert_id} expires {when}",
            f"{name} expires on {expires:%d %b %Y}. Renew it or log the CPE you still need before then.")


def expiry_notification(credential: dict, today: date) -> dict | None:
    """The notification the daily alert job would create for one credential record (or None).

    Used directly by the mock repository; the job writes the same fields to the notifications table.
    """
    expires = credential.get("expires")
    if isinstance(expires, str):
        expires = date.fromisoformat(expires)
    threshold = alert_threshold(expires, today)
    if threshold is None:
        return None
    title, body = alert_text(credential["name"], credential["cert_id"], expires, today)
    return {"kind": "expiry", "ref_id": str(credential["id"]), "threshold": threshold, "title": title,
            "body": body, "due_date": expires.isoformat()}
