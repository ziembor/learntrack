"""Scheduler (ADR-17): `uv run python -m backend.scheduler`.

Every minute it makes sure the current period's jobs exist, each with a dedupe key naming its period,
so restarts or a second scheduler never queue a period twice. Jobs may be queued ahead of time with a
future run_at; the worker runs them when due.
"""

import argparse
import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from backend.db import make_engine, make_sessionmaker
from backend.jobs import queue
from backend.settings import Settings, get_settings

log = logging.getLogger("learntrack.scheduler")
TICK_SECONDS = 60


@dataclass(frozen=True)
class Planned:
    kind: str
    dedupe_key: str
    run_at: datetime


def due_jobs(now: datetime, tz: ZoneInfo) -> list[Planned]:
    """The jobs that should exist for the period containing `now` (an aware datetime)."""
    local = now.astimezone(tz)
    d: date = local.date()

    def at(day: date, hh: int, mm: int = 0) -> datetime:
        return datetime.combine(day, time(hh, mm), tz).astimezone(timezone.utc)

    plans = [Planned("alerts.expiry", f"alerts.expiry:{d.isoformat()}", at(d, 6))]
    if d.weekday() < 5:  # the ECB publishes reference rates on working days, around 16:00 CET
        plans.append(Planned("fx.sync", f"fx.sync:{d.isoformat()}", at(d, 16, 30)))
    year, week, weekday = d.isocalendar()
    sunday = d + timedelta(days=7 - weekday)
    plans.append(Planned("maintenance", f"maintenance:{year}-W{week:02d}", at(sunday, 3)))
    return plans


async def tick(sessionmaker, now: datetime, tz: ZoneInfo) -> list[str]:
    """Enqueue this period's jobs. Returns the dedupe keys that were new."""
    new = []
    async with sessionmaker() as s, s.begin():
        for p in due_jobs(now, tz):
            _, created = await queue.enqueue(s, p.kind, dedupe_key=p.dedupe_key, run_at=p.run_at)
            if created:
                new.append(p.dedupe_key)
    return new


async def main(settings: Settings, once: bool) -> None:
    tz = ZoneInfo(settings.scheduler_timezone)
    engine = make_engine(settings.database_url)
    sessionmaker = make_sessionmaker(engine)
    log.info("Scheduler running (%s, tick %d s)", tz.key, TICK_SECONDS)
    try:
        while True:
            new = await tick(sessionmaker, datetime.now(timezone.utc), tz)
            if new:
                log.info("Queued %s", ", ".join(new))
            if once:
                print(f"Queued: {', '.join(new) or 'nothing new'}")
                return
            await asyncio.sleep(TICK_SECONDS)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--once", action="store_true", help="queue this period's jobs, then exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        asyncio.run(main(get_settings(), args.once))
    except KeyboardInterrupt:
        pass
