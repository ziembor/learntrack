"""Phase 4 background work (ADR-17): queue semantics, worker, scheduler, handlers. No network."""

import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import asyncpg
import httpx
import pytest
from sqlalchemy import delete, select, text

from backend.domain.alerts import alert_threshold, expiry_notification
from backend.jobs import queue
from backend.jobs.fx_ecb import FxFeedError, parse_ecb_daily
from backend.scheduler import due_jobs
from backend.settings import Settings
from tests.conftest import TEST_DB_URL, TODAY

ECB_SAMPLE = (Path(__file__).resolve().parent.parent / "fixtures" / "feeds" / "ecb_eurofxref_sample.xml").read_bytes()
BERLIN = ZoneInfo("Europe/Berlin")


# ---- pure rules ------------------------------------------------------------------------------------
def test_parse_ecb_daily():
    day = parse_ecb_daily(ECB_SAMPLE, wanted={"EUR", "PLN", "USD"})
    assert day.as_of == date(2020, 1, 2)
    assert day.per_eur == {"EUR": Decimal(1), "PLN": Decimal("4.2544"), "USD": Decimal("1.1193")}
    assert "JPY" in parse_ecb_daily(ECB_SAMPLE).per_eur


@pytest.mark.parametrize("bad", [b"<html>nope</html>", b"not xml", ECB_SAMPLE.replace(b"4.2544", b"-1")])
def test_parse_ecb_rejects_bad_feeds(bad):
    with pytest.raises(FxFeedError):
        parse_ecb_daily(bad, wanted={"EUR", "PLN", "USD"})


def test_parse_ecb_requires_wanted_currencies():
    with pytest.raises(FxFeedError, match="SEK"):
        parse_ecb_daily(ECB_SAMPLE, wanted={"EUR", "SEK"})


@pytest.mark.parametrize("days_left, expected", [
    (None, None), (-1, None), (0, 30), (20, 30), (30, 30), (31, 60), (60, 60), (61, 90), (90, 90), (91, None),
])
def test_alert_threshold(days_left, expected):
    expires = None if days_left is None else TODAY + timedelta(days=days_left)
    assert alert_threshold(expires, TODAY) == expected


def test_expiry_notification_text():
    n = expiry_notification({"id": "c1", "cert_id": "AZ-500", "name": "Azure Security Engineer",
                             "expires": (TODAY + timedelta(days=1)).isoformat()}, TODAY)
    assert n["title"] == "AZ-500 expires tomorrow" and n["threshold"] == 30


def test_scheduler_plans_periods():
    weekday = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)  # Friday
    keys = {p.kind: p for p in due_jobs(weekday, BERLIN)}
    assert keys["fx.sync"].dedupe_key == "fx.sync:2026-11-27"
    assert keys["fx.sync"].run_at == datetime(2026, 11, 27, 15, 30, tzinfo=timezone.utc)  # 16:30 CET
    assert keys["alerts.expiry"].dedupe_key == "alerts.expiry:2026-11-27"
    assert keys["maintenance"].dedupe_key == "maintenance:2026-W48"
    assert keys["maintenance"].run_at == datetime(2026, 11, 29, 2, 0, tzinfo=timezone.utc)  # Sunday 03:00 CET
    sunday = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
    assert "fx.sync" not in {p.kind for p in due_jobs(sunday, BERLIN)}  # no ECB rates at weekends


def test_backoff_grows_and_caps():
    assert [queue.backoff(n).total_seconds() for n in (1, 2, 3)] == [30, 60, 120]
    assert queue.backoff(30) == queue.BACKOFF_MAX


# ---- queue against PostgreSQL --------------------------------------------------------------------------
@pytest.fixture
def db(api_client):
    """A sessionmaker on the migrated test DB, with an empty queue. Yields a runner for async test bodies."""
    from backend.db import make_engine, make_sessionmaker

    def run(fn):
        async def go():
            engine = make_engine(TEST_DB_URL)
            sm = make_sessionmaker(engine)
            try:
                async with sm() as s, s.begin():
                    await s.execute(text("DELETE FROM background_jobs"))
                return await fn(sm)
            finally:
                await engine.dispose()
        return asyncio.run(go())

    return run


def _ctx(sm, handler_http=None, today=lambda: TODAY):
    from backend.jobs.handlers import JobContext

    http = handler_http or httpx.AsyncClient()
    settings = Settings(_env_file=None, database_url=TEST_DB_URL)
    return JobContext(sm, http, settings, today, settings.raw_database_url)


def test_enqueue_is_idempotent_per_dedupe_key(db):
    async def body(sm):
        async with sm() as s, s.begin():
            a, created_a = await queue.enqueue(s, "fx.sync", dedupe_key="fx.sync:2026-11-27")
        async with sm() as s, s.begin():
            b, created_b = await queue.enqueue(s, "fx.sync", dedupe_key="fx.sync:2026-11-27")
        async with sm() as s, s.begin():
            await s.execute(text("UPDATE background_jobs SET status = 'done'"))
        async with sm() as s, s.begin():
            c, created_c = await queue.enqueue(s, "fx.sync", dedupe_key="fx.sync:2026-11-27")
        return a, created_a, b, created_b, c, created_c

    a, created_a, b, created_b, c, created_c = db(body)
    assert created_a and not created_b and not created_c
    assert a["id"] == b["id"] == c["id"]
    assert c["status"] == "done"  # a finished period is not queued again


def test_concurrent_claims_never_share_a_job(db):
    async def body(sm):
        async with sm() as s, s.begin():
            for i in range(5):
                await queue.enqueue(s, "noop", {"i": i})

        async def claimer(name):
            got = []
            while True:
                async with sm() as s, s.begin():
                    job = await queue.claim(s, name, timedelta(minutes=5))
                    if job is None:
                        return got
                    got.append(job.id)
                    await asyncio.sleep(0.01)  # hold the row lock a moment

        return await asyncio.gather(*(claimer(f"w{i}") for i in range(3)))

    results = db(body)
    ids = [j for r in results for j in r]
    assert len(ids) == 5 and len(set(ids)) == 5


def test_future_jobs_are_not_claimed_early(db):
    async def body(sm):
        async with sm() as s, s.begin():
            await queue.enqueue(s, "noop", run_at=datetime.now(timezone.utc) + timedelta(hours=1))
        async with sm() as s, s.begin():
            return await queue.claim(s, "w", timedelta(minutes=5))

    assert db(body) is None


def test_expired_lease_is_reclaimed(db):
    async def body(sm):
        async with sm() as s, s.begin():
            job, _ = await queue.enqueue(s, "noop")
        async with sm() as s, s.begin():
            first = await queue.claim(s, "crashed-worker", timedelta(seconds=-1))  # lease already over
        async with sm() as s, s.begin():
            nothing_yet = await queue.claim(s, "w2", timedelta(minutes=5))
            reaped = await queue.reap_expired_leases(s)
        async with sm() as s, s.begin():
            again = await queue.claim(s, "w2", timedelta(minutes=5))
        return job, first, nothing_yet, reaped, again

    job, first, nothing_yet, reaped, again = db(body)
    assert first.id == again.id and str(again.id) == job["id"]
    assert nothing_yet is None and reaped == 1 and again.attempts == 2


def test_failures_back_off_then_go_dead(db):
    async def body(sm):
        async with sm() as s, s.begin():
            await queue.enqueue(s, "flaky", max_attempts=2)
        statuses = []
        for _ in range(2):
            async with sm() as s, s.begin():
                await s.execute(text("UPDATE background_jobs SET run_at = now() - interval '1 second'"))
                job = await queue.claim(s, "w", timedelta(minutes=5))
            async with sm() as s, s.begin():
                statuses.append(await queue.fail(s, job, "boom"))
                row = (await s.execute(text("SELECT run_at > now() AS later, last_error FROM background_jobs")))\
                    .mappings().one()
                statuses.append(row["later"])
        return statuses

    assert db(body) == ["failed", True, "dead", False]


def test_worker_runs_handlers_and_records_outcomes(db):
    from backend.worker import Worker

    async def ok(ctx, job):
        return {"echo": job.payload["x"]}

    async def broken(ctx, job):
        raise RuntimeError("upstream said no")

    async def body(sm):
        async with sm() as s, s.begin():
            a, _ = await queue.enqueue(s, "ok", {"x": 7})
            b, _ = await queue.enqueue(s, "broken")
            c, _ = await queue.enqueue(s, "unknown.kind")
        worker = Worker(_ctx(sm), handlers={"ok": ok, "broken": broken}, worker_id="test")
        ran = await worker.drain()
        async with sm() as s:
            return ran, [await queue.get_job(s, j["id"]) for j in (a, b, c)]

    ran, (a, b, c) = db(body)
    assert ran == 3
    assert a["status"] == "done" and a["result"] == {"echo": 7}
    assert b["status"] == "failed" and "upstream said no" in b["last_error"]
    assert c["status"] == "dead" and "No handler" in c["last_error"]  # retrying cannot help


def test_notify_wakes_a_listener(db):
    async def body(sm):
        conn = await asyncpg.connect(Settings(_env_file=None, database_url=TEST_DB_URL).raw_database_url)
        got = asyncio.get_running_loop().create_future()
        await conn.add_listener(queue.CHANNEL, lambda _c, _pid, _ch, payload: got.done() or got.set_result(payload))
        try:
            async with sm() as s, s.begin():
                await queue.enqueue(s, "fx.sync", dedupe_key="notify-test")
                await asyncio.sleep(0.2)
                assert not got.done()  # NOTIFY is delivered on commit, not before
            return await asyncio.wait_for(got, timeout=5)
        finally:
            await conn.close()

    assert db(body) == "fx.sync"


# ---- handlers ------------------------------------------------------------------------------------------------
def test_fx_sync_handler_upserts_feed_rates(db):
    from backend.jobs.handlers import fx_sync
    from backend.models import FxRate

    seen = []

    def feed(request):
        seen.append(str(request.url))
        return httpx.Response(200, content=ECB_SAMPLE)

    async def body(sm):
        async with httpx.AsyncClient(transport=httpx.MockTransport(feed)) as http:
            ctx = _ctx(sm, http)
            job = queue.Job(id=None, kind="fx.sync", payload={}, tenant_id=None, user_id=None, attempts=1,
                            max_attempts=5)
            first = await fx_sync(ctx, job)
            await fx_sync(ctx, job)  # at-least-once delivery: a second run changes nothing
        async with sm() as s, s.begin():
            rows = (await s.scalars(select(FxRate).where(FxRate.as_of == date(2020, 1, 2)))).all()
            rates = {r.currency: r.per_eur for r in rows}
            await s.execute(delete(FxRate).where(FxRate.as_of == date(2020, 1, 2)))  # keep the demo rates current
        return first, rates

    first, rates = db(body)
    assert seen[0].startswith("https://www.ecb.europa.eu/")
    assert first["as_of"] == "2020-01-02"
    assert rates == {"EUR": Decimal(1), "PLN": Decimal("4.2544"), "USD": Decimal("1.1193")}


def test_fx_sync_handler_fails_on_http_error(db):
    from backend.jobs.handlers import fx_sync

    async def body(sm):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503))) as http:
            job = queue.Job(id=None, kind="fx.sync", payload={}, tenant_id=None, user_id=None, attempts=1,
                            max_attempts=5)
            await fx_sync(_ctx(sm, http), job)

    with pytest.raises(httpx.HTTPStatusError):
        db(body)


def test_expiry_alerts_fire_once_per_threshold(db, api_client):
    from backend.jobs.handlers import expiry_alerts
    from backend.models import Notification

    job = queue.Job(id=None, kind="alerts.expiry", payload={}, tenant_id=None, user_id=None, attempts=1,
                    max_attempts=5)

    async def body(sm):
        async with sm() as s, s.begin():
            await s.execute(delete(Notification))
        first = await expiry_alerts(_ctx(sm), job)
        second = await expiry_alerts(_ctx(sm), job)
        later = await expiry_alerts(_ctx(sm, today=lambda: TODAY + timedelta(days=45)), job)
        return first, second, later

    first, second, later = db(body)
    assert first["created"] >= 1
    assert second["created"] == 0  # same day, same thresholds: nothing new
    assert later["created"] >= 1  # crossing into a smaller threshold makes a new alert

    # Alex (AZ-500 expires in 21 days) now sees it through the API, and can mark it read.
    h = {"X-Dev-User": "alex"}
    items = api_client.get("/api/v1/notifications", headers=h).json()
    az = [n for n in items if n["title"].startswith("AZ-500")]
    assert az and az[0]["threshold"] == 30 and not az[0]["read"]
    unread = len(api_client.get("/api/v1/notifications", params={"unread": True}, headers=h).json())
    assert api_client.post("/api/v1/notifications/read", json={"ids": [az[0]["id"]]}, headers=h).json() == {"updated": 1}
    assert len(api_client.get("/api/v1/notifications", params={"unread": True}, headers=h).json()) == unread - 1
    assert api_client.post("/api/v1/notifications/read", json={"ids": None}, headers=h).json()["updated"] == unread - 1
    # Sam never sees Alex's notifications.
    assert all(n["ref_id"] != az[0]["ref_id"]
               for n in api_client.get("/api/v1/notifications", headers={"X-Dev-User": "sam"}).json())


def test_fx_refresh_api_queues_one_job_per_minute(db, api_client):
    db(lambda sm: asyncio.sleep(0))  # empty queue
    h = {"X-Dev-User": "alex"}
    a = api_client.post("/api/v1/fx/refresh", headers=h)
    b = api_client.post("/api/v1/fx/refresh", headers=h)
    assert a.status_code == 202 and a.json()["status"] == "queued" and a.json()["kind"] == "fx.sync"
    assert b.json()["id"] == a.json()["id"]
    assert api_client.get(f"/api/v1/jobs/{a.json()['id']}", headers=h).json()["id"] == a.json()["id"]
    assert api_client.get("/api/v1/fx/last-sync", headers=h).json()["id"] == a.json()["id"]
    # Another user cannot read Alex's job.
    assert api_client.get(f"/api/v1/jobs/{a.json()['id']}", headers={"X-Dev-User": "sam"}).status_code == 404


def test_mock_repository_notifications_and_fx_refresh():
    from app_ui.data.mock_repo import MockRepository

    repo = MockRepository({}, "alex", TODAY)
    items = repo.list_notifications()
    assert any(n["title"].startswith("AZ-500") for n in items) and not any(n["read"] for n in items)
    first = items[0]["id"]
    assert repo.mark_notifications_read([first]) == 1
    assert first not in {n["id"] for n in repo.list_notifications(unread_only=True)}
    assert repo.mark_notifications_read() == len(items) - 1
    assert repo.list_notifications(unread_only=True) == []
    job = repo.refresh_fx()
    assert job["status"] == "done" and repo.get_job(job["id"]) == job == repo.last_fx_sync()


def test_last_fx_sync_ignores_jobs_scheduled_for_later(db, api_client):
    async def body(sm):
        async with sm() as s, s.begin():
            done, _ = await queue.enqueue(s, "fx.sync", dedupe_key="fx.sync:2026-11-27")
            await s.execute(text("UPDATE background_jobs SET status = 'done', finished_at = now(), "
                                 "run_at = now() - interval '1 day'"))
            await queue.enqueue(s, "fx.sync", dedupe_key="fx.sync:tomorrow",
                                run_at=datetime.now(timezone.utc) + timedelta(hours=8))
        return done

    done = db(body)
    last = api_client.get("/api/v1/fx/last-sync", headers={"X-Dev-User": "alex"}).json()
    assert last["id"] == done["id"] and last["status"] == "done"


def test_api_repository_notifications_and_jobs(db, api_client):
    """The UI's HTTP client (not only the raw routes): query params, bodies and response shapes."""
    from app_ui.data.api_repo import ApiRepository
    from backend.jobs.handlers import expiry_alerts
    from backend.models import Notification

    job = queue.Job(id=None, kind="alerts.expiry", payload={}, tenant_id=None, user_id=None, attempts=1,
                    max_attempts=5)

    async def body(sm):
        async with sm() as s, s.begin():
            await s.execute(delete(Notification))
        await expiry_alerts(_ctx(sm), job)

    db(body)
    repo = ApiRepository(api_client, "alex", TODAY)
    everything = repo.list_notifications()
    unread = repo.list_notifications(unread_only=True)
    assert everything and len(unread) == len(everything)
    assert repo.mark_notifications_read([unread[0]["id"]]) == 1
    assert len(repo.list_notifications(unread_only=True)) == len(unread) - 1
    assert repo.mark_notifications_read() == len(unread) - 1
    assert repo.list_notifications(unread_only=True) == []
    queued = repo.refresh_fx()
    assert queued["status"] == "queued" and repo.get_job(queued["id"])["id"] == queued["id"]
    assert repo.last_fx_sync()["id"] == queued["id"]


def test_a_renewed_credential_alerts_again(db, api_client):
    from sqlalchemy import select, update

    from backend.jobs.handlers import expiry_alerts
    from backend.models import Credential, Notification

    job = queue.Job(id=None, kind="alerts.expiry", payload={}, tenant_id=None, user_id=None, attempts=1,
                    max_attempts=5)

    async def body(sm):
        async with sm() as s, s.begin():
            await s.execute(delete(Notification))
            cred = await s.scalar(select(Credential).where(Credential.cert_id == "AZ-500").limit(1))
            cid, expires = cred.id, cred.expires
        try:
            await expiry_alerts(_ctx(sm, today=lambda: expires - timedelta(days=20)), job)
            async with sm() as s, s.begin():
                await s.execute(update(Credential).where(Credential.id == cid)
                                .values(expires=expires + timedelta(days=365)))
            next_year = _ctx(sm, today=lambda: expires + timedelta(days=345))
            await expiry_alerts(next_year, job)
            await expiry_alerts(next_year, job)
            async with sm() as s:
                due = list(await s.scalars(select(Notification.due_date).where(Notification.ref_id == cid)
                                           .order_by(Notification.due_date)))
        finally:
            async with sm() as s, s.begin():
                await s.execute(update(Credential).where(Credential.id == cid).values(expires=expires))
                await s.execute(delete(Notification))
        return due, expires

    due, expires = db(body)
    assert due == [expires, expires + timedelta(days=365)]
