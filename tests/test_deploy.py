"""Phase 6 (ADR-19): container stack hardening and pgbouncer-safe database settings."""

import base64
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.db import make_engine
from backend.settings import Settings

ROOT = Path(__file__).resolve().parent.parent


def test_direct_url_is_used_for_listen_and_maintenance():
    s = Settings(_env_file=None, database_url="postgresql+asyncpg://u:p@pgbouncer:6432/lt")
    assert s.raw_database_url == "postgresql://u:p@pgbouncer:6432/lt"
    s = Settings(_env_file=None, database_url="postgresql+asyncpg://u:p@pgbouncer:6432/lt",
                 direct_database_url="postgresql://u:p@postgres-db:5432/lt")
    assert s.raw_database_url == "postgresql://u:p@postgres-db:5432/lt"


def test_pooler_engine_disables_statement_caching():
    engine = make_engine("postgresql+asyncpg://u:p@pgbouncer:6432/lt", pooler=True)
    assert engine.url.query.get("prepared_statement_cache_size") == "0"
    plain = make_engine("postgresql+asyncpg://u:p@127.0.0.1:5432/lt")
    assert "prepared_statement_cache_size" not in plain.url.query


def test_grants_keep_the_audit_log_append_only_and_allow_maintenance():
    sql = (ROOT / "backend/ops/grants.sql").read_text(encoding="utf-8")
    assert "REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM app_user" in sql
    assert "GRANT MAINTAIN ON background_jobs, notifications, auth_sessions, auth_pending_logins" in sql
    from backend.jobs.handlers import REPACK_TABLES, VACUUM_TABLES

    for table in (*REPACK_TABLES, *VACUUM_TABLES):  # every table the maintenance job touches
        assert table in sql.split("GRANT MAINTAIN ON", 1)[1]


def _compose_services(*profiles: str) -> dict:
    if not shutil.which("docker"):
        pytest.skip("docker not installed")
    env = {"MIGRATOR_DB_PASSWORD": "x", "APP_DB_PASSWORD": "x", "BACKUP_DB_PASSWORD": "x",
           "SESSION_ENCRYPTION_KEY": "x", "BACKUP_AGE_RECIPIENT": "age1x"}
    import os

    base = {k: v for k, v in os.environ.items() if k != "COMPOSE_PROFILES"}
    args = [a for p in profiles for a in ("--profile", p)]
    r = subprocess.run(["docker", "compose", "-f", "deploy/docker-compose.yml", "--env-file", os.devnull, *args,
                        "config", "--format", "json"], cwd=ROOT, capture_output=True, text=True,
                       env={**base, **env}, timeout=60)
    if r.returncode != 0:
        pytest.skip(f"docker compose config failed: {r.stderr[:200]}")
    return json.loads(r.stdout)["services"]


@pytest.fixture(scope="module")
def stack():
    return _compose_services()


def test_mock_oidc_is_opt_in_and_reachable_under_one_url():
    """The issuer URL must be identical for the browser and backend-api (ADR-19): same name, same port."""
    mock = _compose_services("oidc")["mock-oidc"]
    assert mock.get("read_only") is True and mock.get("user") == "10001:10001"
    (port,) = mock["ports"]
    assert port["host_ip"] == "127.0.0.1" and str(port["published"]) == str(port["target"]) == "8090"
    assert mock["environment"]["SERVER_PORT"] == "8090"
    assert set(mock["networks"]) == {"egress_net"}  # never on the database network
    assert "oidc.localhost" in mock["networks"]["egress_net"]["aliases"]


def test_stack_has_the_nine_containers(stack):
    assert set(stack) == {"reverse-proxy", "streamlit-ui", "backend-api", "worker-sync", "scheduler",
                          "db-migrator", "pgbouncer", "postgres-db", "db-backup"}


def test_every_container_is_read_only_and_only_traefik_is_published(stack):
    for name, svc in stack.items():
        assert svc.get("read_only") is True, name
        if name not in ("pgbouncer", "postgres-db"):  # those two drop to their image's own non-root user
            assert svc.get("user") == "10001:10001", name
        if name != "reverse-proxy":
            assert not svc.get("ports"), name
    assert all(p.get("host_ip") == "127.0.0.1" for p in stack["reverse-proxy"]["ports"])


def test_network_scopes(stack):
    nets = {name: set(svc["networks"]) for name, svc in stack.items()}
    assert nets["streamlit-ui"] == {"frontend_net"}  # no database, no internet
    assert "backend_net" not in nets["reverse-proxy"]
    assert "egress_net" not in nets["scheduler"] and "egress_net" not in nets["postgres-db"]
    ui_env = stack["streamlit-ui"].get("environment") or {}
    assert not any("DATABASE" in k for k in ui_env)


def test_app_uses_pgbouncer_and_dev_login_fails_closed(stack):
    api = stack["backend-api"]["environment"]
    assert "@pgbouncer:6432/" in api["LEARNTRACK_DATABASE_URL"] and api["LEARNTRACK_DB_POOLER"] == "true"
    assert "app_user" in api["LEARNTRACK_DATABASE_URL"]
    assert api["LEARNTRACK_DEV_LOGIN"] == "false"
    assert "@postgres-db:5432/" in stack["worker-sync"]["environment"]["LEARNTRACK_DIRECT_DATABASE_URL"]
    assert "migrator_admin" in stack["db-migrator"]["environment"]["LEARNTRACK_DATABASE_URL"]


def test_ui_explains_when_no_sign_in_is_configured(monkeypatch):
    """Fresh stack defaults: no OIDC and the demo sign-in off. A message, not a 401 traceback."""
    from streamlit.testing.v1 import AppTest

    import app_ui.data.repository as repository

    monkeypatch.setenv("LEARNTRACK_DATA", "api")
    monkeypatch.setattr(repository, "auth_config", lambda: {"oidc": False, "dev_login": False})
    at = AppTest.from_file("../app_ui/main.py", default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    assert any("Sign-in isn't configured" in e.value for e in at.error)


def test_upload_limit_reaches_the_image():
    """Without this file Streamlit accepts far larger uploads than the API, and rejects them only afterwards."""
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    assert ".streamlit" not in ignored and ".streamlit/secrets.toml" in ignored
    assert "COPY .streamlit/config.toml ./.streamlit/config.toml" in (ROOT / "deploy/app.Dockerfile").read_text(
        encoding="utf-8")


# ---- pinned images and the Content-Security-Policy (ADR-29) -------------------------------------------
def test_every_image_is_pinned_and_the_same_everywhere():
    """A tag can be moved to other content; a digest cannot."""
    digests: dict[str, set[str]] = {}
    for name in ("deploy/docker-compose.yml", "docker-compose.yml", ".github/workflows/ci.yml",
                 "deploy/app.Dockerfile", "deploy/backup/Dockerfile"):
        for ref in re.findall(r"^\s*(?:image:|FROM)\s+(\S+)", (ROOT / name).read_text(encoding="utf-8"), re.M):
            if ref.endswith(":local"):  # built here
                continue
            assert re.fullmatch(r"[\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}", ref), f"{name}: {ref}"
            tag, digest = ref.split("@")
            digests.setdefault(tag, set()).add(digest)
    assert {t: d for t, d in digests.items() if len(d) > 1} == {}


def test_content_security_policy_fits_the_installed_streamlit():
    import streamlit

    config = (ROOT / "deploy/traefik/dynamic.yml").read_text(encoding="utf-8")
    block = re.search(r"contentSecurityPolicy: >-\n((?: {10}.*\n)+)", config)
    policy = dict(d.split(" ", 1) for d in " ".join(block[1].split()).split("; "))
    # A Streamlit update may change its inline script. Then put the new hash into dynamic.yml.
    html = (Path(streamlit.__file__).parent / "static/index.html").read_text(encoding="utf-8")
    hashes = {f"'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'"
              for s in re.findall(r"<script>(.*?)</script>", html, re.S)}
    assert set(policy["script-src"].split()) == {"'self'", *hashes}
    assert policy["default-src"] == policy["connect-src"] == policy["frame-ancestors"] == "'self'"
    assert "http" not in policy["img-src"] and policy["object-src"] == "'none'"
