# costrep

Turns a jsonl token usage log plus a json price table into per-day and
per-model cost rows. A model missing from the price table is a hard error,
so the totals never quietly drop spend.

    python -m costrep usage.jsonl --prices prices.json

Each log line needs `timestamp`, `model`, `input_tokens` and `output_tokens`.
Prices are given per million tokens:

    {"models": {"small": {"input": 0.25, "output": 1.00}}}

Use `--json` for machine readable rows, or `--since` / `--until` to trim the
range. Tests: `python -m unittest discover -s tests`.
