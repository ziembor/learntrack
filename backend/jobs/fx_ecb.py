"""ECB euro foreign exchange reference rates (daily XML, rates per 1 EUR)."""

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

ECB_DAILY_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
SOURCE = "ECB euro foreign exchange reference rates"
_NS = "{http://www.ecb.int/vocabulary/2002-08-01/eurofxref}"


class FxFeedError(ValueError):
    pass


@dataclass(frozen=True)
class FxDay:
    as_of: date
    per_eur: dict[str, Decimal]  # always includes EUR = 1


def parse_ecb_daily(xml: bytes | str, wanted: set[str] | None = None) -> FxDay:
    """Parse eurofxref-daily.xml. `wanted` limits the currencies kept (EUR is always 1)."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise FxFeedError(f"Not an ECB rates document: {exc}") from exc
    day = next((c for c in root.iter(f"{_NS}Cube") if c.get("time")), None)
    if day is None:
        raise FxFeedError("ECB document has no dated rates.")
    try:
        as_of = date.fromisoformat(day.get("time"))
    except ValueError as exc:
        raise FxFeedError(f"Bad ECB date {day.get('time')!r}.") from exc
    rates: dict[str, Decimal] = {"EUR": Decimal(1)}
    for cube in day.iter(f"{_NS}Cube"):
        ccy, rate = cube.get("currency"), cube.get("rate")
        if not ccy or rate is None or (wanted and ccy not in wanted):
            continue
        try:
            value = Decimal(rate)
        except InvalidOperation as exc:
            raise FxFeedError(f"Bad ECB rate for {ccy}: {rate!r}.") from exc
        if value <= 0:
            raise FxFeedError(f"Non-positive ECB rate for {ccy}.")
        rates[ccy] = value
    missing = (wanted or set()) - rates.keys()
    if missing:
        raise FxFeedError(f"ECB feed has no rate for {', '.join(sorted(missing))}.")
    return FxDay(as_of, rates)
