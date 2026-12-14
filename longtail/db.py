"""SQLite persistence for pool snapshots and alerts."""

from __future__ import annotations

import json
import sqlite3
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    address TEXT NOT NULL,
    name TEXT,
    seen_at TEXT NOT NULL,
    source TEXT,
    price_usd REAL,
    fdv_usd REAL,
    reserve_usd REAL,
    volume_h24 REAL,
    price_change_h1 REAL,
    tx_h1 INTEGER,
    score REAL,
    components TEXT
);
CREATE INDEX IF NOT EXISTS idx_snap_addr ON snapshots(address);
CREATE INDEX IF NOT EXISTS idx_snap_seen ON snapshots(seen_at);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    address TEXT NOT NULL,
    name TEXT,
    created_at TEXT NOT NULL,
    score REAL NOT NULL,
    reasons TEXT NOT NULL,
    reserve_usd REAL,
    volume_h24 REAL,
    price_change_h1 REAL
);
CREATE INDEX IF NOT EXISTS idx_alert_addr ON alerts(address);
CREATE INDEX IF NOT EXISTS idx_alert_created ON alerts(created_at);
"""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    # -- writes ---------------------------------------------------------
    def save_snapshot(self, pool, score, seen_at: datetime | None = None):
        seen_at = seen_at or utcnow()
        self.conn.execute(
            """INSERT INTO snapshots
               (address, name, seen_at, source, price_usd, fdv_usd, reserve_usd,
                volume_h24, price_change_h1, tx_h1, score, components)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                pool.address, pool.name, seen_at.isoformat(), pool.source,
                pool.price_usd, pool.fdv_usd, pool.reserve_usd,
                pool.volume.get("h24", 0.0), pool.price_change.get("h1", 0.0),
                pool.tx_count("h1"), score.total, json.dumps(score.components),
            ),
        )
        self.conn.commit()

    def save_alert(self, pool, score, created_at: datetime | None = None) -> int:
        created_at = created_at or utcnow()
        cur = self.conn.execute(
            """INSERT INTO alerts
               (address, name, created_at, score, reasons, reserve_usd,
                volume_h24, price_change_h1)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                pool.address, pool.name, created_at.isoformat(), score.total,
                json.dumps(score.reasons), pool.reserve_usd,
                pool.volume.get("h24", 0.0), pool.price_change.get("h1", 0.0),
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def alerted_recently(self, address: str, within_hours: float = 1.0) -> bool:
        cutoff = (utcnow() - timedelta(hours=within_hours)).isoformat()
        row = self.conn.execute(
            "SELECT 1 FROM alerts WHERE address = ? AND created_at >= ? LIMIT 1",
            (address, cutoff),
        ).fetchone()
        return row is not None

    # -- reads ----------------------------------------------------------
    def alerts_for_date(self, date_str: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM alerts WHERE substr(created_at, 1, 10) = ? ORDER BY score DESC",
            (date_str,),
        ).fetchall()
        return [self._alert_dict(r) for r in rows]

    def latest_alerts(self, limit: int = 100) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM alerts ORDER BY created_at DESC, score DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [self._alert_dict(r) for r in rows]

    # Minimum prior sightings before a pool's own history is trusted as a
    # baseline. Most pools are seen once and churn out of the feeds; the
    # persistent (mostly trending) pools are the ones a baseline can
    # meaningfully describe.
    MIN_HISTORY_SIGHTINGS = 3

    def pool_history(self, address: str, limit: int = 48) -> dict | None:
        """Baseline stats from this pool's own previous snapshots.

        Returns the median 24h volume, reserve and last-hour tx count
        over the pool's most recent ``limit`` snapshots, or None when
        the pool has been seen fewer than MIN_HISTORY_SIGHTINGS times.
        Callers must query *before* saving the current snapshot so a
        pool is never compared against itself.
        """
        rows = self.conn.execute(
            """SELECT volume_h24, reserve_usd, tx_h1 FROM snapshots
               WHERE address = ? ORDER BY seen_at DESC LIMIT ?""",
            (address, limit),
        ).fetchall()
        if len(rows) < self.MIN_HISTORY_SIGHTINGS:
            return None
        return {
            "sightings": len(rows),
            "median_volume_h24": statistics.median(r["volume_h24"] or 0.0 for r in rows),
            "median_reserve_usd": statistics.median(r["reserve_usd"] or 0.0 for r in rows),
            "median_tx_h1": statistics.median(r["tx_h1"] or 0 for r in rows),
        }

    def snapshot_count_for_date(self, date_str: str) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS n FROM snapshots WHERE substr(seen_at, 1, 10) = ?",
            (date_str,),
        ).fetchone()
        return int(row["n"])

    def notable_movers(self, date_str: str, limit: int = 5) -> list[dict]:
        rows = self.conn.execute(
            """SELECT name, address, price_change_h1, volume_h24, reserve_usd
               FROM snapshots
               WHERE substr(seen_at, 1, 10) = ?
               ORDER BY ABS(price_change_h1) DESC LIMIT ?""",
            (date_str, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _alert_dict(row: sqlite3.Row) -> dict:
        d = dict(row)
        try:
            d["reasons"] = json.loads(d.get("reasons") or "[]")
        except json.JSONDecodeError:
            d["reasons"] = []
        return d
