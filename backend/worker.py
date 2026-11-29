"""Background worker (ADR-17): `uv run python -m backend.worker`.

Waits on LISTEN learntrack_jobs (a raw asyncpg connection: pooled connections cannot hold a LISTEN),
and also polls, because notifications sent while the worker is down are lost. Run several workers if
needed: FOR UPDATE SKIP LOCKED hands each job to exactly one of them.
"""

import argparse
import asyncio
import logging
import os
import socket
import traceback
from datetime import timedelta

import asyncpg
import httpx

from backend.db import make_engine, make_sessionmaker
from backend.jobs import queue
from backend.jobs.handlers import HANDLERS, Handler, JobContext
from backend.settings import Settings, get_settings, today

log = logging.getLogger("learntrack.worker")


class Worker:
    def __init__(self, ctx: JobContext, handlers: dict[str, Handler] | None = None,
                 worker_id: str | None = None) -> None:
        self.ctx = ctx
        self.handlers = HANDLERS if handlers is None else handlers
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}"
        self.lease = timedelta(seconds=ctx.settings.job_lease_seconds)

    async def run_once(self) -> queue.Job | None:
        """Claim and run at most one due job. Returns it, or None if nothing was due."""
        async with self.ctx.sessionmaker() as s, s.begin():
            reaped = await queue.reap_expired_leases(s)
            job = await queue.claim(s, self.worker_id, self.lease)
        if reaped:
            log.warning("Requeued %d job(s) whose lease expired", reaped)
        if job is None:
            return None
        handler = self.handlers.get(job.kind)
        log.info("Running %s %s (attempt %d/%d)", job.kind, job.id, job.attempts, job.max_attempts)
        try:
            if handler is None:
                raise LookupError(f"No handler for job kind {job.kind!r}")
            result = await handler(self.ctx, job)
        except Exception as exc:  # noqa: BLE001 - every failure is recorded on the job
            detail = "".join(traceback.format_exception_only(exc)).strip()
            async with self.ctx.sessionmaker() as s, s.begin():
                status = await queue.fail(s, job, detail, permanent=handler is None)
            log.warning("Job %s %s %s: %s", job.kind, job.id, status, detail)
        else:
            async with self.ctx.sessionmaker() as s, s.begin():
                await queue.complete(s, job, result)
            log.info("Job %s %s done: %s", job.kind, job.id, result)
        return job

    async def drain(self, limit: int = 1000) -> int:
        n = 0
        while n < limit and await self.run_once() is not None:
            n += 1
        return n

    async def run_forever(self) -> None:
        wake = asyncio.Event()
        conn = await asyncpg.connect(self.ctx.raw_dsn)
        await conn.add_listener(queue.CHANNEL, lambda *_: wake.set())
        log.info("Worker %s listening on %s (poll every %.0f s)", self.worker_id, queue.CHANNEL,
                 self.ctx.settings.worker_poll_seconds)
        try:
            while True:
                wake.clear()
                await self.drain()
                try:
                    await asyncio.wait_for(wake.wait(), timeout=self.ctx.settings.worker_poll_seconds)
                except TimeoutError:
                    pass
        finally:
            await conn.close()


async def main(settings: Settings, once: bool) -> None:
    engine = make_engine(settings.database_url)
    async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": "LearnTrack-worker"}) as http:
        ctx = JobContext(make_sessionmaker(engine), http, settings, today, settings.raw_database_url)
        worker = Worker(ctx)
        try:
            if once:
                print(f"Ran {await worker.drain()} job(s).")
            else:
                await worker.run_forever()
        finally:
            await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--once", action="store_true", help="run every due job, then exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        asyncio.run(main(get_settings(), args.once))
    except KeyboardInterrupt:
        pass
