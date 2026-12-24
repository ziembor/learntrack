"""API response behaviour that needs no database."""

from __future__ import annotations

from email.message import Message

import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app
from backend.api.downloads import attachment_headers
from backend.settings import Settings


class _Session:
    """Stands in for a session whose commit fails."""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def scalar(self, _query):
        return "PostgreSQL"

    def begin(self):
        return _FailingCommit()


class _FailingCommit:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        raise RuntimeError("commit failed")


def test_failed_commit_is_not_reported_as_success():
    with TestClient(create_app(Settings(dev_login=True)), raise_server_exceptions=False) as client:
        client.app.state.sessionmaker = _Session
        assert client.get("/healthz").status_code == 500


def test_every_route_uses_one_session_scope():
    """A second scope for the same dependency would open a second session and transaction."""
    from fastapi.routing import iter_route_contexts

    def walk(dependant):
        for d in dependant.dependencies:
            if getattr(d.call, "__qualname__", "").endswith("create_app.<locals>.session"):
                yield d.scope
            yield from walk(d)

    app = create_app(Settings(dev_login=True))
    scopes = [s for r in iter_route_contexts(app.routes) if getattr(r, "dependant", None) for s in walk(r.dependant)]
    assert scopes and set(scopes) == {"function"}


@pytest.mark.parametrize("name", ["zaświadczenie.pdf", "scan.pdf", "50% off; a'b.pdf", "証明書.png"])
def test_download_name_survives_the_header(name):
    value = attachment_headers(name)["Content-Disposition"]
    value.encode("latin-1")  # what the server does with it
    message = Message()
    message["Content-Disposition"] = value.split("; filename*=")[0]
    assert message.get_filename()  # the fallback for old clients is readable too
    message.replace_header("Content-Disposition", "attachment; filename*=" + value.split("; filename*=")[1])
    assert message.get_filename() == name


def test_download_name_cannot_break_out_of_the_header():
    value = attachment_headers('a"\r\nX-Evil: 1\\.pdf')["Content-Disposition"]
    assert "\r" not in value and "\n" not in value and value.count('"') == 2
    assert 'filename="evidence"' in attachment_headers("\n")["Content-Disposition"]


@pytest.mark.parametrize(("model", "body", "field"), [
    ("ProfilePatch", {"display_name": None}, "display_name"),
    ("ActivityIn", {"title": "X", "status": None}, "status"),
    ("CredentialPatch", {"name": None}, "name"),
    ("CyclePatch", {"amf_paid": None}, "amf_paid"),
])
def test_null_in_a_required_field_is_rejected(model, body, field):
    from pydantic import ValidationError

    from backend.api import schemas

    with pytest.raises(ValidationError, match=f"{field} cannot be null"):
        getattr(schemas, model)(**body)
    getattr(schemas, model)()  # leaving it out is a normal partial update


def test_null_and_nan_get_a_422(api_client):
    h = {"X-Dev-User": "alex"}
    r = api_client.patch("/api/v1/me", json={"display_name": None}, headers=h)
    assert r.status_code == 422 and "cannot be null" in r.text
    body = '{"category": "webinar", "credits": NaN, "activity_date": "2026-05-01", "credential": "CISSP"}'
    r = api_client.post("/api/v1/cpe/validate", content=body, headers=h | {"Content-Type": "application/json"})
    assert r.status_code == 422
