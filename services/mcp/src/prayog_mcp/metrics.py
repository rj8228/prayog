"""Prometheus, condensed: each series becomes its latest value and its extremes with their times."""

import asyncio
import math
import time
from typing import Any

from pydantic import BaseModel, Field

from prayog_mcp.desk import Desk
from prayog_mcp.formats import when

MAX_SERIES = 20
MAX_POINTS = 60
SCRAPE_SECONDS = 5  # deploy/compose/prometheus/prometheus.yml

# Is each service up, then the Grafana dashboard's own queries
# (deploy/compose/grafana/dashboards/prayog-exchange.json), so the assistant and the dashboard never
# disagree about what a signal means.
_LATENCY = (
    "histogram_quantile({q}, sum by (le) "
    '(rate(prayog_order_latency_seconds_bucket{{kind="new"}}[1m]))) * 1000'
)
SIGNALS: dict[str, str] = {
    "exchange_up": 'max(up{job="exchange"})',
    "post_trade_up": 'max(up{job="post-trade"})',
    "commands_per_second": "sum(rate(prayog_input_seq[1m]))",
    "new_order_latency_p50_ms": _LATENCY.format(q="0.5"),
    "new_order_latency_p99_ms": _LATENCY.format(q="0.99"),
    "ring_slots_in_use": "max(65536 - prayog_ring_remaining)",
    "kafka_connected": "max(prayog_kafka_connected)",
    "kafka_lag_events": "max(prayog_kafka_lag)",
    "ledger_behind_exchange_events": (
        "max(prayog_kafka_published_seq) - max(prayog_posttrade_last_event)"
    ),
    "gc_pause_max_ms": "max(max_over_time(jvm_gc_pause_seconds_max[1m])) * 1000",
}


class Series(BaseModel):
    labels: dict[str, str]
    latest: float | None = Field(
        description="Null when the series had no value at the end, e.g. its service was down"
    )
    minimum: float
    minimum_at: str
    maximum: float
    maximum_at: str
    average: float


class QueryResult(BaseModel):
    query: str
    start: str
    end: str
    step_seconds: int
    series: list[Series]
    series_left_out: int


class Signal(BaseModel):
    name: str
    query: str
    summary: Series | None = Field(description="Null when there was no data")


class Signals(BaseModel):
    start: str
    end: str
    signals: list[Signal]


def _series(raw: dict[str, Any], end: int, step: int) -> Series | None:
    points = [(at, float(value)) for at, value in raw["values"]]
    finite = [(at, value) for at, value in points if math.isfinite(value)]
    if not finite:
        return None  # e.g. a latency quantile while nothing traded
    low = min(finite, key=lambda p: p[1])
    high = max(finite, key=lambda p: p[1])
    # A service that died keeps its old samples: its last one is history, not the latest value.
    last_at, latest = points[-1]
    current = math.isfinite(latest) and last_at > end - step
    return Series(
        labels=raw["metric"],
        latest=_round(latest) if current else None,
        minimum=_round(low[1]),
        minimum_at=_at(low[0]),
        maximum=_round(high[1]),
        maximum_at=_at(high[0]),
        average=_round(sum(value for _, value in finite) / len(finite)),
    )


def _round(value: float) -> float:
    return float(f"{value:.6g}")


def _at(seconds: float) -> str:
    return when(int(seconds * 1_000_000))


def _range(minutes: int, minutes_ago: int, now: float) -> tuple[int, int, int]:
    end = int(now) - minutes_ago * 60
    step = max(SCRAPE_SECONDS, math.ceil(minutes * 60 / MAX_POINTS))
    return end - minutes * 60, end, step


async def _fetch(desk: Desk, promql: str, start: int, end: int, step: int) -> list[dict[str, Any]]:
    data = await desk.prometheus(
        "/api/v1/query_range",
        {"query": promql, "start": start, "end": end, "step": step, "timeout": "8s"},
    )
    return data["result"]


async def query(
    desk: Desk, promql: str, minutes: int, minutes_ago: int, now: float | None = None
) -> QueryResult:
    start, end, step = _range(minutes, minutes_ago, now or time.time())
    raw = await _fetch(desk, promql, start, end, step)
    found = [s for s in (_series(r, end, step) for r in raw) if s]
    return QueryResult(
        query=promql,
        start=_at(start),
        end=_at(end),
        step_seconds=step,
        series=found[:MAX_SERIES],
        series_left_out=max(0, len(found) - MAX_SERIES),
    )


async def signals(desk: Desk, minutes: int, minutes_ago: int, now: float | None = None) -> Signals:
    start, end, step = _range(minutes, minutes_ago, now or time.time())
    answers = await asyncio.gather(
        *(_fetch(desk, promql, start, end, step) for promql in SIGNALS.values())
    )
    return Signals(
        start=_at(start),
        end=_at(end),
        signals=[
            Signal(name=name, query=promql, summary=_series(raw[0], end, step) if raw else None)
            for (name, promql), raw in zip(SIGNALS.items(), answers, strict=True)
        ],
    )
