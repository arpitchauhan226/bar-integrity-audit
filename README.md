# Bar Integrity Audit

A small, dependency-free Python tool to inspect timestamped OHLC(V) CSV data before using it for research or backtests. It is intended to make common data defects visible without silently repairing the input.

## Quick start

Requires Python 3.11 or newer. No network access or market-data account is needed.

```sh
python bar_audit.py examples/clean.csv --interval-seconds 60
python bar_audit.py examples/problematic.csv --interval-seconds 60
python -m unittest discover -s tests -v
```

Export the machine-readable report:

```sh
python bar_audit.py bars.csv --interval-seconds 60 > audit.json
```

A status of error yields exit code 1; an invalid file or arguments yields 2; clean results and spacing warnings return 0. Do not redirect output to the input filename.

## Input contract

CSV header: `timestamp,open,high,low,close`, optionally `volume`. Additional columns are ignored for value checks. Timestamps must be ISO 8601 with a UTC offset (e.g. `2025-01-01T00:00:00Z`). Use `--assume-utc` only when you independently know all naive timestamps are UTC. Convert exchange-specific formats and local time zones before using this tool. Each row must have the same field count as the header. Values are finite decimal numbers; volume, when present, must be nonnegative. Both sample files are synthetic, not real market data.

## Checks

- Malformed rows, invalid timestamps, NaN/infinite or nonnumeric prices, impossible OHLC relationships and invalid volumes.
- Duplicate timestamp detection, including different offset representations of the same instant; conflicting valid duplicate values are separately flagged.
- Out-of-order timestamps in the original file.
- Fixed-interval spacing deviations and possible missing grid slots in sorted unique timestamps.
- SHA-256 input fingerprint, deterministic JSON, capped examples per issue.

## Interpret carefully

A gap is a warning, not proof of missing data: overnight closures, weekends, DST schedules and market holidays may be normal. No exchange calendar or session boundary is assumed. The audit uses timestamps even if their associated prices are invalid; inspect both spacing and value issues. A duplicate is compared against the first value-valid observation. The reported value-valid row count is not a count of unique usable bars. The auditor does not assess data-provider accuracy, bid/ask execution, look-ahead leakage or profitability. It holds timestamps in memory, so very large files may require a future streaming implementation. The input must remain unchanged while being audited.

## Contributing

Real bug reports, reproducible examples using synthetic or redistribution-permitted data, and substantive code fixes are welcome. See CONTRIBUTING.md. Do not submit account credentials or private market data. Public usage and adoption have not yet been established; this is an initial candidate release.

## License

MIT. See LICENSE. This initial implementation was developed with AI assistance; maintainers are responsible for reviewing and testing it.
