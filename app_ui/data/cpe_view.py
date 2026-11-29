"""CPE page helpers: unclaimed roadmap items and the audit pack (pure, testable)."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from typing import Any, Callable, Iterable, Mapping

Record = Mapping[str, Any]


def unclaimed_activities(activities: Iterable[Record], entries: Iterable[Record]) -> list[Record]:
    """Finished roadmap items not yet claimed (matched by linked activity id, or by title)."""
    entries = list(entries)
    ids = {e.get("activity_id") for e in entries if e.get("activity_id")}
    titles = {str(e["title"]).strip().lower() for e in entries}
    return [a for a in activities if a.get("status") == "done" and a["id"] not in ids
            and str(a["title"]).strip().lower() not in titles]


def _safe(name: str, limit: int = 60) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return (cleaned or "file")[:limit]


def audit_pack(
    credential: str,
    entries: Iterable[Record],
    evidence: Iterable[Record],
    get_payload: Callable[[str], bytes | None],
) -> bytes:
    """A zip for an audit: claims.csv, one folder of files per claim, and a README listing gaps."""
    entries = sorted((e for e in entries if e["credential"] == credential), key=lambda e: (e["activity_date"], e["title"]))
    by_entry: dict[str, list[Record]] = {}
    for f in evidence:
        by_entry.setdefault(f["entry_id"], []).append(f)

    buf = io.BytesIO()
    missing_claims, missing_files = [], []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        rows = io.StringIO()
        w = csv.writer(rows)
        w.writerow(["date", "title", "category", "group", "credits", "exam_code", "summary", "evidence_files"])
        for n, e in enumerate(entries, 1):
            files = by_entry.get(e["id"], [])
            folder = f"evidence/{n:03d}_{e['activity_date']}_{_safe(e['title'], 40)}"
            names = []
            for f in files:
                payload = get_payload(f["id"])
                if payload is None:
                    missing_files.append(f"{e['activity_date']} {e['title']}: {f['filename']}")
                    continue
                path = f"{folder}/{_safe(f['filename'])}"
                z.writestr(path, payload)
                names.append(path)
            if not files:
                missing_claims.append(f"{e['activity_date']} {e['title']} ({e['credits']} CPE)")
            w.writerow([e["activity_date"], e["title"], e["category"], e["group"], e["credits"],
                        e.get("exam_code") or "", e.get("summary") or "", "; ".join(names)])
        z.writestr("claims.csv", rows.getvalue())
        readme = [f"{credential} CPE audit pack", "", f"Claims: {len(entries)}",
                  f"Total credits: {sum(float(e['credits']) for e in entries):g}", ""]
        if missing_claims:
            readme += ["Claims without any evidence:", *[f"- {m}" for m in missing_claims], ""]
        if missing_files:
            readme += ["Files listed but not stored in this workspace (demo data):", *[f"- {m}" for m in missing_files], ""]
        if not (missing_claims or missing_files):
            readme.append("Every claim has its evidence in this pack.")
        z.writestr("README.txt", "\n".join(readme) + "\n")
    return buf.getvalue()
