"""Self-test: scoring behaviour on the recorded fixtures.

Run from the project root:
    python tests/test_scoring.py
or with pytest:
    python -m pytest tests/ -q

Asserts:
  * the crafted extreme anomaly (MOONCAT / SOL) IS flagged, with reasons
  * the crafted calm pool (STABLE / SOL) is NOT flagged
  * every fixture pool scores within [0, 100]
  * the full demo pipeline (fixture source -> agent -> SQLite) raises
    at least one alert and persists it
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from longtail.agent import run_cycle
from longtail.datasource import FixtureSource
from longtail.db import Store
from longtail.models import pool_from_attributes
from longtail.fixtures import FIXTURE_POOLS
from longtail.scoring import DEFAULT_THRESHOLD, score_pool

ANOMALY_ADDR = "FixtureAnomaly1111111111111111111111111111"
CALM_ADDR = "FixtureCalm22222222222222222222222222222222"


def _scores_by_addr():
    return {
        pool_from_attributes(a).address: score_pool(pool_from_attributes(a))
        for a in FIXTURE_POOLS
    }


def test_score_bounds():
    for addr, s in _scores_by_addr().items():
        assert 0.0 <= s.total <= 100.0, f"{addr}: score {s.total} out of bounds"


def test_anomaly_flagged():
    s = _scores_by_addr()[ANOMALY_ADDR]
    assert s.total >= DEFAULT_THRESHOLD, f"anomaly scored only {s.total}"
    assert len(s.reasons) >= 3, f"anomaly should carry several reasons, got {s.reasons}"
    # every major component should contribute to an extreme event
    for comp in ("turnover", "tx_intensity", "momentum", "imbalance"):
        assert s.components.get(comp, 0) > 0, f"component {comp} did not fire"


def test_calm_not_flagged():
    s = _scores_by_addr()[CALM_ADDR]
    assert s.total < DEFAULT_THRESHOLD, f"calm pool scored {s.total}, must stay below threshold"
    assert s.total < 20, f"calm pool should score near zero, got {s.total}"


def test_pipeline_persists_alerts():
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "test.db")
        try:
            result = run_cycle(FixtureSource(), store, limit=50, emit=False)
            assert result.pools_seen == len(FIXTURE_POOLS)
            flagged = {p.address for p, _, _ in result.alerts}
            assert ANOMALY_ADDR in flagged, "pipeline did not flag the anomaly pool"
            assert CALM_ADDR not in flagged, "pipeline flagged the calm pool"
            persisted = store.latest_alerts(limit=50)
            assert any(a["address"] == ANOMALY_ADDR for a in persisted)
        finally:
            store.close()


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS {t.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL {t.__name__}: {e}")
    print(f"{len(tests) - failed}/{len(tests)} tests passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
