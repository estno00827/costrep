import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from costrep.cli import main


class CliTest(unittest.TestCase):
    def _write(self, root, name, text):
        path = Path(root) / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_json_output_for_single_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            usage = self._write(
                tmp,
                "usage.jsonl",
                json.dumps(
                    {
                        "timestamp": "2024-05-01T09:00:00Z",
                        "model": "small",
                        "input_tokens": 1_000_000,
                        "output_tokens": 0,
                    }
                )
                + "\n",
            )
            prices = self._write(
                tmp, "prices.json", json.dumps({"models": {"small": {"input": 0.25, "output": 1.0}}})
            )
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = main([str(usage), "--prices", str(prices), "--json"])
            self.assertEqual(code, 0)
            payload = json.loads(buffer.getvalue())
            self.assertEqual(payload["rows"][0]["model"], "small")
            self.assertAlmostEqual(payload["rows"][0]["cost_usd"], 0.25)

    def test_empty_log_prints_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            usage = self._write(tmp, "usage.jsonl", "")
            prices = self._write(
                tmp, "prices.json", json.dumps({"models": {"small": {"input": 1.0, "output": 1.0}}})
            )
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = main([str(usage), "--prices", str(prices)])
            self.assertEqual(code, 0)
            self.assertIn("cost_usd", buffer.getvalue())

    def test_unknown_model_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            usage = self._write(
                tmp,
                "usage.jsonl",
                json.dumps(
                    {"timestamp": "2024-05-01", "model": "huge", "input_tokens": 5, "output_tokens": 5}
                )
                + "\n",
            )
            prices = self._write(
                tmp, "prices.json", json.dumps({"models": {"small": {"input": 1.0, "output": 1.0}}})
            )
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                code = main([str(usage), "--prices", str(prices)])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
