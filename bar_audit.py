"""Offline audit of OHLC(V) CSV bars; never changes input data."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

VERSION = "0.1.0"
REQUIRED = ("timestamp", "open", "high", "low", "close")

def parse_timestamp(value: str, assume_utc: bool = False) -> datetime:
    value = value.strip()
    # A date alone is not a bar timestamp.
    if len(value) < 16 or value[10] not in ("T", " "):
        raise ValueError("timestamp must include a date and time")
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        if not assume_utc:
            raise ValueError("timestamp has no UTC offset")
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)

def finite_decimal(value: str) -> Decimal:
    number = Decimal(value.strip())
    if not number.is_finite():
        raise ValueError("non-finite value")
    return number

def audit(path: Path, interval_seconds: int, assume_utc: bool = False,
          max_examples: int = 20) -> dict:
    """Return deterministic counts and bounded examples. Gaps are warnings, not proof of missing data."""
    if interval_seconds <= 0 or max_examples < 0:
        raise ValueError("interval must be positive and example limit nonnegative")
    counts: Counter = Counter()
    examples: dict[str, list] = {}
    row_count = 0
    seen: dict[datetime, tuple | None] = {}
    last: datetime | None = None
    valid_rows = 0
    errors = {"malformed_row", "invalid_timestamp", "invalid_price", "invalid_ohlc",
              "invalid_volume", "duplicate_timestamp", "conflicting_duplicate", "out_of_order"}

    def flag(kind: str, **details) -> None:
        counts[kind] += 1
        if len(examples.setdefault(kind, [])) < max_examples:
            examples[kind].append(details)

    # Hash the original file bytes, independent of text decoding.
    with path.open("rb") as raw:
        digest = hashlib.file_digest(raw, "sha256").hexdigest()
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)):
            raise ValueError("duplicate CSV header")
        missing = [field for field in REQUIRED if field not in fields]
        if missing:
            raise ValueError("missing required columns: " + ", ".join(missing))
        optional_volume = "volume" in fields
        for row in reader:
            row_count += 1
            line = reader.line_num
            if None in row or any(value is None for value in row.values()):
                flag("malformed_row", line=line)
                continue
            try:
                timestamp = parse_timestamp(row["timestamp"], assume_utc)
            except (ValueError, OverflowError):
                flag("invalid_timestamp", line=line)
                continue
            if last is not None and timestamp < last:
                flag("out_of_order", line=line, timestamp=timestamp.isoformat())
            last = timestamp
            valid = True
            try:
                prices = tuple(finite_decimal(row[key]) for key in REQUIRED[1:])
            except (ValueError, InvalidOperation):
                prices = None
                flag("invalid_price", line=line)
                valid = False
            if prices is not None:
                o, h, l, c = prices
                if h < max(o, l, c) or l > min(o, h, c):
                    flag("invalid_ohlc", line=line)
                    valid = False
            volume = None
            if optional_volume:
                try:
                    volume = finite_decimal(row["volume"])
                    if volume < 0:
                        raise ValueError("negative volume")
                except (ValueError, InvalidOperation):
                    flag("invalid_volume", line=line)
                    valid = False
            signature = (*prices, volume) if valid else None
            if timestamp in seen:
                flag("duplicate_timestamp", line=line, timestamp=timestamp.isoformat())
                if signature is not None and seen[timestamp] is not None and seen[timestamp] != signature:
                    flag("conflicting_duplicate", line=line, timestamp=timestamp.isoformat())
                # Retain first valid observation for comparison against subsequent observations.
                if seen[timestamp] is None and signature is not None:
                    seen[timestamp] = signature
            else:
                seen[timestamp] = signature
            if valid:
                valid_rows += 1

    timestamps = sorted(seen)
    interval = timedelta(seconds=interval_seconds)
    missing_slots = 0
    for left, right in zip(timestamps, timestamps[1:]):
        delta = right - left
        if delta % interval:
            flag("irregular_spacing", start=left.isoformat(), end=right.isoformat(),
                 seconds=delta.total_seconds())
        if delta > interval:
            # Count expected grid locations strictly before the next timestamp.
            slots = (delta - timedelta(microseconds=1)) // interval
            missing_slots += slots
            flag("gap", start=left.isoformat(), end=right.isoformat(), potential_slots=slots)
    if row_count == 0:
        flag("empty_dataset")
    return {
        "schema_version": 1,
        "tool_version": VERSION,
        "input_sha256": digest,
        "interval_seconds": interval_seconds,
        "naive_timestamps_assumed_utc": assume_utc,
        "rows": row_count,
        "value_valid_rows": valid_rows,
        "unique_parseable_timestamps": len(timestamps),
        "first_timestamp": timestamps[0].isoformat() if timestamps else None,
        "last_timestamp": timestamps[-1].isoformat() if timestamps else None,
        "potential_missing_slots": missing_slots,
        "issue_counts": dict(sorted(counts.items())),
        "examples": dict(sorted(examples.items())),
        "status": "error" if any(counts[k] for k in errors) or not row_count else
                  "warning" if counts else "ok",
        "limitations": [
            "Gap inspection uses a fixed elapsed-time interval, not an exchange calendar.",
            "Parseable timestamps are used for spacing even when prices are invalid.",
            "value_valid_rows excludes malformed values but includes duplicate/out-of-order rows.",
            "Source authenticity, execution quality, and trading profitability are not assessed.",
        ],
    }

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    parser.add_argument("--interval-seconds", type=int, required=True)
    parser.add_argument("--assume-utc", action="store_true", help="Interpret offset-less timestamps as UTC (only if known).")
    parser.add_argument("--max-examples", type=int, default=20)
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    try:
        result = audit(args.csv_path, args.interval_seconds, args.assume_utc, args.max_examples)
    except (ValueError, OSError, csv.Error) as exc:
        print(f"Audit failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if result["status"] == "error" else 0

if __name__ == "__main__":
    raise SystemExit(main())
