"""Command line entry point for the token cost reporter."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .report import (
    RecordError,
    aggregate,
    filter_days,
    format_table,
    load_prices,
    parse_day,
    read_records,
    totals_payload,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="costrep",
        description="Aggregate token usage logs into per-day and per-model cost tables.",
    )
    parser.add_argument("usage", type=Path, help="jsonl file with one usage record per line")
    parser.add_argument("--prices", type=Path, required=True, help="json file with per-model prices")
    parser.add_argument("--json", action="store_true", dest="as_json", help="print json instead of a table")
    parser.add_argument("--since", type=parse_day, default=None, help="first day to include")
    parser.add_argument("--until", type=parse_day, default=None, help="last day to include")
    return parser


def run(args: argparse.Namespace) -> int:
    prices = load_prices(args.prices)
    table = filter_days(aggregate(read_records(args.usage), prices), args.since, args.until)
    if args.as_json:
        json.dump(totals_payload(table), sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print(format_table(table))
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except (OSError, RecordError) as exc:
        print(f"costrep: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
