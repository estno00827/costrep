import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from costrep.report import (
    Price,
    RecordError,
    Totals,
    aggregate,
    filter_days,
    format_table,
    load_prices,
    parse_day,
    read_records,
    totals_payload,
)


class ParseDayTest(unittest.TestCase):
    def test_date_only(self):
        self.assertEqual(parse_day("2024-05-01"), date(2024, 5, 1))

    def test_zulu_timestamp(self):
        self.assertEqual(parse_day("2024-05-01T23:30:00Z"), date(2024, 5, 1))

    def test_offset_timestamp_keeps_local_day(self):
        self.assertEqual(parse_day("2024-05-02T01:00:00+02:00"), date(2024, 5, 2))

    def test_garbage_raises(self):
        with self.assertRaises(RecordError):
            parse_day("not a date")


class PriceTest(unittest.TestCase):
    def test_cost_uses_per_million_rates(self):
        price = Price(input_per_million=3.0, output_per_million=15.0)
        self.assertAlmostEqual(price.cost(1_000_000, 0), 3.0)
        self.assertAlmostEqual(price.cost(0, 200_000), 3.0)


class LoadPricesTest(unittest.TestCase):
    def test_reads_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prices.json"
            path.write_text(json.dumps({"models": {"small": {"input": 1, "output": 2}}}), encoding="utf-8")
            table = load_prices(path)
        self.assertEqual(table["small"], Price(1.0, 2.0))

    def test_missing_models_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prices.json"
            path.write_text("{}", encoding="utf-8")
            with self.assertRaises(RecordError):
                load_prices(path)


class AggregateTest(unittest.TestCase):
    def setUp(self):
        self.prices = {"small": Price(1.0, 2.0)}

    def _records(self, lines):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "usage.jsonl"
            path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
            return list(read_records(path))

    def test_groups_by_day_and_model(self):
        records = self._records(
            [
                {"timestamp": "2024-05-01T10:00:00Z", "model": "small", "input_tokens": 100, "output_tokens": 10},
                {"timestamp": "2024-05-01T11:00:00Z", "model": "small", "input_tokens": 200, "output_tokens": 20},
            ]
        )
        totals = aggregate(records, self.prices)[(date(2024, 5, 1), "small")]
        self.assertEqual(totals.requests, 2)
        self.assertEqual(totals.input_tokens, 300)
        self.assertAlmostEqual(totals.cost_usd, (300 * 1.0 + 30 * 2.0) / 1_000_000)

    def test_unknown_model_raises(self):
        records = self._records(
            [{"timestamp": "2024-05-01", "model": "huge", "input_tokens": 1, "output_tokens": 1}]
        )
        with self.assertRaises(RecordError):
            aggregate(records, self.prices)

    def test_negative_tokens_raise(self):
        with self.assertRaises(RecordError):
            self._records(
                [{"timestamp": "2024-05-01", "model": "small", "input_tokens": -5, "output_tokens": 1}]
            )


class OutputTest(unittest.TestCase):
    def _table(self):
        return {
            (date(2024, 5, 1), "small"): Totals(
                requests=1, input_tokens=1_000_000, output_tokens=0, cost_usd=1.0
            )
        }

    def test_table_has_header_and_total(self):
        text = format_table(self._table())
        self.assertIn("cost_usd", text)
        self.assertIn("total", text)

    def test_payload_is_json_ready(self):
        payload = totals_payload(self._table())
        self.assertEqual(payload["rows"][0]["model"], "small")
        self.assertAlmostEqual(payload["total_cost_usd"], 1.0)

    def test_filter_days_trims_range(self):
        table = filter_days(self._table(), since=date(2024, 5, 2))
        self.assertEqual(table, {})


if __name__ == "__main__":
    unittest.main()
