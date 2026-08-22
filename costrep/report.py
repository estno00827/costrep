"""Aggregate token usage logs into per-day and per-model cost tables."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Iterator, Mapping

MILLION = 1_000_000
HEADER = ("day", "model", "requests", "input", "output", "cost_usd")
ROW = "{:<10}  {:<20}  {:>8}  {:>10}  {:>10}  {:>10.4f}"


class RecordError(ValueError):
    """Raised when a usage record or price entry cannot be interpreted."""


@dataclass(frozen=True)
class Price:
    """Per-million-token prices for one model."""

    input_per_million: float
    output_per_million: float

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        """Return the dollar cost of a single request."""
        return (
            input_tokens * self.input_per_million
            + output_tokens * self.output_per_million
        ) / MILLION


@dataclass(frozen=True)
class UsageRecord:
    """One line of the usage log, reduced to the fields we bill on."""

    day: date
    model: str
    input_tokens: int
    output_tokens: int


@dataclass
class Totals:
    """Accumulated counters for one day and model pair."""

    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    def add(self, record: UsageRecord, price: Price) -> None:
        self.requests += 1
        self.input_tokens += record.input_tokens
        self.output_tokens += record.output_tokens
        self.cost_usd += price.cost(record.input_tokens, record.output_tokens)


def parse_day(value: str) -> date:
    """Turn an ISO date or timestamp into the calendar day it belongs to."""
    text = str(value).strip()
    if not text:
        raise RecordError("timestamp is empty")
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        if len(candidate) == 10:
            return date.fromisoformat(candidate)
        return datetime.fromisoformat(candidate).date()
    except ValueError as exc:
        raise RecordError(f"bad timestamp: {value!r}") from exc


def load_prices(path: Path) -> dict[str, Price]:
    """Read the price table, keyed by model name."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    models = payload.get("models")
    if not isinstance(models, dict) or not models:
        raise RecordError("prices file needs a non-empty 'models' object")
    table: dict[str, Price] = {}
    for name, entry in models.items():
        try:
            table[name] = Price(float(entry["input"]), float(entry["output"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise RecordError(f"bad price entry for model {name!r}") from exc
    return table


def read_records(path: Path) -> Iterator[UsageRecord]:
    """Yield one usage record per non-empty jsonl line."""
    with Path(path).open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError as exc:
                raise RecordError(f"line {number}: invalid json") from exc
            yield _record_from(payload, number)


def _record_from(payload: Mapping[str, object], number: int) -> UsageRecord:
    if not isinstance(payload, dict):
        raise RecordError(f"line {number}: record must be an object")
    model = payload.get("model")
    if not isinstance(model, str) or not model:
        raise RecordError(f"line {number}: missing model")
    try:
        record = UsageRecord(
            day=parse_day(str(payload.get("timestamp", ""))),
            model=model,
            input_tokens=int(payload.get("input_tokens", 0)),
            output_tokens=int(payload.get("output_tokens", 0)),
        )
    except (TypeError, ValueError) as exc:
        raise RecordError(f"line {number}: {exc}") from exc
    if record.input_tokens < 0 or record.output_tokens < 0:
        raise RecordError(f"line {number}: token counts must be positive")
    return record


def aggregate(
    records: Iterator[UsageRecord], prices: Mapping[str, Price]
) -> dict[tuple[date, str], Totals]:
    """Sum requests, tokens and cost per day and model."""
    table: dict[tuple[date, str], Totals] = {}
    for record in records:
        price = prices.get(record.model)
        if price is None:
            raise RecordError(f"no price for model {record.model!r}")
        table.setdefault((record.day, record.model), Totals()).add(record, price)
    return table


def filter_days(
    table: Mapping[tuple[date, str], Totals],
    since: date | None = None,
    until: date | None = None,
) -> dict[tuple[date, str], Totals]:
    """Keep only rows inside the inclusive day range."""
    return {
        key: value
        for key, value in table.items()
        if (since is None or key[0] >= since) and (until is None or key[0] <= until)
    }


def format_table(table: Mapping[tuple[date, str], Totals]) -> str:
    """Render the aggregate table as fixed width text with a total row."""
    lines = ["{:<10}  {:<20}  {:>8}  {:>10}  {:>10}  {:>10}".format(*HEADER)]
    lines.append("-" * len(lines[0]))
    total = Totals()
    for (day, model), totals in sorted(table.items()):
        lines.append(
            ROW.format(
                day.isoformat(),
                model,
                totals.requests,
                totals.input_tokens,
                totals.output_tokens,
                totals.cost_usd,
            )
        )
        total.requests += totals.requests
        total.input_tokens += totals.input_tokens
        total.output_tokens += totals.output_tokens
        total.cost_usd += totals.cost_usd
    lines.append("-" * len(lines[0]))
    lines.append(
        ROW.format(
            "total",
            "",
            total.requests,
            total.input_tokens,
            total.output_tokens,
            total.cost_usd,
        )
    )
    return "\n".join(lines)


def totals_payload(table: Mapping[tuple[date, str], Totals]) -> dict:
    """Build the json friendly view of the aggregate table."""
    rows = []
    for (day, model), totals in sorted(table.items()):
        rows.append(
            {
                "day": day.isoformat(),
                "model": model,
                "requests": totals.requests,
                "input_tokens": totals.input_tokens,
                "output_tokens": totals.output_tokens,
                "cost_usd": round(totals.cost_usd, 6),
            }
        )
    return {"rows": rows, "total_cost_usd": round(sum(row["cost_usd"] for row in rows), 6)}
