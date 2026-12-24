"""Response headers for file downloads."""

from urllib.parse import quote


def attachment_headers(filename: str) -> dict[str, str]:
    """Content-Disposition for any file name. Headers are Latin-1, so other letters go in ``filename*`` (RFC 6266)."""
    name = "".join(ch for ch in filename if ch.isprintable() and ch not in '"\\') or "evidence"
    fallback = name.encode("ascii", "replace").decode("ascii").replace("?", "_")
    encoded = quote(name.encode("utf-8", "replace"), safe="")
    return {"Content-Disposition": f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"}
