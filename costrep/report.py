"""Aggregate token usage logs into per-day and per-model cost tables."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Iterator, Mapping

MILLION = 1_000_000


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
