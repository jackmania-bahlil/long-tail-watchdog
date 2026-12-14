"""The watchdog agent: research -> monitor -> decide -> act.

One cycle:
  1. RESEARCH  pull new + trending Solana pools from the data source
  2. MONITOR   snapshot every pool into SQLite
  3. DECIDE    score each pool with the transparent anomaly scorer
  4. ACT       pools at/above the threshold become alerts (stored,
               printed as structured lines, fed to summary + dashboard)
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from .datasource import DataSource
from .db import Store
from .scoring import DEFAULT_THRESHOLD, score_pool


# Calibration gate (2026-12-07, see CALIBRATION-2026-12-07.md): most
# high-score alerts were pools that had ALREADY crashed — a 1h drop of
# 80%+ is a corpse, not an early warning — and reserve data can be
# zero/stale, which inflates the turnover component. Scores are NOT
# changed (snapshots keep the full comparable history); only alert
# emission is gated on the pool not being already-crashed and having
# some real liquidity.
CRASHED_H1_PCT = -80.0
MIN_RESERVE_USD = 100.0


def _alertable(pool) -> bool:
    """True unless the pool already crashed or lacks real liquidity."""
    if pool.price_change.get("h1", 0.0) <= CRASHED_H1_PCT:
        return False
    return pool.reserve_usd >= MIN_RESERVE_USD


@dataclass
class CycleResult:
    pools_seen: int = 0
    alerts: list = field(default_factory=list)  # list of (pool, score, alert_id)
    source_name: str = ""


def run_cycle(
    source: DataSource,
    store: Store,
    threshold: float = DEFAULT_THRESHOLD,
    limit: int = 20,
    network: str = "solana",
    dedupe_hours: float = 1.0,
    emit: bool = True,
) -> CycleResult:
    """Run one poll-score-alert cycle. Prints one structured line per alert."""
    pools_by_addr = {}
    for fetch in (source.new_pools, source.trending_pools):
        for pool in fetch(limit=limit, network=network):
            pools_by_addr[pool.address] = pool  # de-duplicate by address

    result = CycleResult(pools_seen=len(pools_by_addr), source_name=source.name)

    for pool in pools_by_addr.values():
        # Baseline history is read BEFORE this cycle's snapshot is
        # saved, so a pool is only ever compared to its own past.
        history = store.pool_history(pool.address)
        score = score_pool(pool, history=history)
        store.save_snapshot(pool, score)
        if (
            score.total >= threshold
            and _alertable(pool)
            and not store.alerted_recently(pool.address, dedupe_hours)
        ):
            alert_id = store.save_alert(pool, score)
            result.alerts.append((pool, score, alert_id))
            if emit:
                print(
                    "ALERT " + json.dumps({
                        "alert_id": alert_id,
                        "pool": pool.name,
                        "address": pool.address,
                        "score": score.total,
                        "components": score.components,
                        "reasons": score.reasons,
                        "reserve_usd": pool.reserve_usd,
                        "volume_h24_usd": pool.volume.get("h24", 0.0),
                        "price_change_h1_pct": pool.price_change.get("h1", 0.0),
                        "source": pool.source,
                    }),
                    flush=True,
                )
    return result


def run_live(
    source: DataSource,
    store: Store,
    cycles: int = 1,
    interval_seconds: int = 300,
    threshold: float = DEFAULT_THRESHOLD,
    limit: int = 20,
) -> list[CycleResult]:
    results = []
    for i in range(cycles):
        result = run_cycle(source, store, threshold=threshold, limit=limit)
        print(
            f"cycle {i + 1}/{cycles}: source={result.source_name} "
            f"pools={result.pools_seen} new_alerts={len(result.alerts)}",
            flush=True,
        )
        results.append(result)
        if i < cycles - 1:
            time.sleep(interval_seconds)
    return results
