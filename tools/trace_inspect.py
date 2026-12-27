#!/usr/bin/env python3
"""Inspect trace/event correlation metadata without reading event payloads."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

_EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_TABLES = ("events", "sensor_windows")


def inspect_database(path: str | Path, event_id: str, *, source: str) -> list[dict[str, str]]:
    if not isinstance(event_id, str) or not _EVENT_ID.fullmatch(event_id):
        raise ValueError("event_id is invalid")
    db_path = Path(path).expanduser().resolve()
    if not db_path.is_file():
        raise ValueError("database path must reference an existing file")
    uri = f"file:{db_path.as_posix()}?mode=ro"
    results: list[dict[str, str]] = []
    with sqlite3.connect(uri, uri=True, timeout=2.0) as db:
        for table in _TABLES:
            columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
            if not {"event_id", "trace_id"}.issubset(columns):
                continue
            rows = db.execute(
                f"SELECT event_id, trace_id FROM {table} WHERE event_id=? AND trace_id IS NOT NULL LIMIT 10",
                (event_id,),
            ).fetchall()
            results.extend(
                {"source": source, "table": table, "event_id": str(row[0]), "trace_id": str(row[1])}
                for row in rows
            )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway-db")
    parser.add_argument("--central-db")
    parser.add_argument("--event-id", required=True)
    args = parser.parse_args(argv)
    if not args.gateway_db and not args.central_db:
        parser.error("at least one of --gateway-db or --central-db is required")
    records: list[dict[str, str]] = []
    if args.gateway_db:
        records.extend(inspect_database(args.gateway_db, args.event_id, source="gateway"))
    if args.central_db:
        records.extend(inspect_database(args.central_db, args.event_id, source="central"))
    print(json.dumps({"event_id": args.event_id, "correlations": records}, sort_keys=True))
    return 0 if records else 1


if __name__ == "__main__":
    raise SystemExit(main())
