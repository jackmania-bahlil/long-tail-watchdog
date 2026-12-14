"""Transparent anomaly scoring.

Every pool gets a 0-100 score built from explainable components.
Each component contributes points only when its signal is genuinely
unusual, and appends a human-readable reason when it fires -- so an
alert never says just "score 82", it says *why*.

Components (max points):
  turnover    30  24h volume relative to liquidity (reserve)
  tx_intensity 25 last-hour transaction rate vs the pool's own 24h
                  average rate (a surge), gated by absolute tx count
  momentum    20  absolute 1h price change
  imbalance   15  buy/sell skew in the last hour
  thinness    10  very low absolute liquidity (easy to manipulate)
  baseline    10  deviation from the pool's OWN snapshot history:
                  current 24h volume / last-hour tx count far above
                  the pool's median level, or liquidity far below it.
                  Only scored when the caller supplies history (the
                  live agent does, from the snapshot store); without
                  history it contributes 0, so offline/demo scores are
                  identical to the original five-component model.

The five original components keep their weights (score history stays
comparable, per the 2026-12-07 calibration); the baseline can only
*add* up to 10 points and the total is clamped to 100.

Default alert threshold: 55.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from .models import Pool

DEFAULT_THRESHOLD = 55.0


@dataclass
class Score:
    total: float
    components: dict = field(default_factory=dict)  # name -> points
    reasons: list = field(default_factory=list)     # human-readable, fired only

    @property
    def is_alert(self, threshold: float = DEFAULT_THRESHOLD) -> bool:
        return self.total >= threshold


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def score_pool(pool: Pool, now: datetime | None = None, history: dict | None = None) -> Score:
    """Score one pool. ``history`` is the optional baseline stats dict
    from Store.pool_history (medians over the pool's own previous
    snapshots); when None, the baseline component contributes 0."""
    now = now or datetime.now(timezone.utc)
    components: dict[str, float] = {}
    reasons: list[str] = []

    reserve = pool.reserve_usd
    vol24 = pool.volume.get("h24", 0.0)
    vol1 = pool.volume.get("h1", 0.0)

    # --- turnover: 24h volume / liquidity -------------------------------
    if reserve > 0:
        ratio = vol24 / reserve
        pts = _clamp((ratio - 0.5) / 3.5, 0.0, 1.0) * 30.0
        components["turnover"] = round(pts, 1)
        if ratio >= 1.0:
            reasons.append(
                f"24h volume ${vol24:,.0f} is {ratio:.1f}x the pool's liquidity "
                f"(${reserve:,.0f}) -- abnormal turnover for its size"
            )
    else:
        components["turnover"] = 0.0

    # --- transaction intensity: last hour vs the pool's own baseline ----
    # A surge means the last hour's tx rate is far above the pool's average
    # hourly rate over 24h. Raw counts alone mislead: a big established pool
    # normally does hundreds of tx/hour, a sleepy one does a handful.
    tx1 = pool.tx_count("h1")
    tx24 = pool.tx_count("h24")
    age_h = pool.age_hours(now)
    if tx1 > 0:
        avg_hourly = (tx24 / 24.0) if tx24 > 0 else float(tx1)
        surge = tx1 / max(avg_hourly, 1.0)
        surge_pts = _clamp((surge - 1.5) / 6.0, 0.0, 1.0)
        activity_gate = _clamp(tx1 / 300.0, 0.0, 1.0)
        pts = surge_pts * activity_gate * 25.0
        components["tx_intensity"] = round(pts, 1)
        if tx1 >= 150 and surge >= 2.0:
            age_note = f" in a pool only {age_h:.1f}h old" if age_h is not None and age_h < 24 else ""
            reasons.append(
                f"{tx1:,} transactions in the last hour ({surge:.1f}x the "
                f"pool's average hourly rate){age_note} -- transaction surge"
            )
    else:
        components["tx_intensity"] = 0.0

    # --- momentum: absolute 1h price change ------------------------------
    chg1 = abs(pool.price_change.get("h1", 0.0))
    pts = _clamp((chg1 - 15) / 185.0, 0.0, 1.0) * 20.0
    components["momentum"] = round(pts, 1)
    if chg1 >= 40:
        direction = "up" if pool.price_change.get("h1", 0.0) > 0 else "down"
        reasons.append(f"price moved {direction} {chg1:.0f}% in the last hour")

    # --- buy/sell imbalance (h1) ------------------------------------------
    t1 = pool.tx.get("h1") or {}
    buys, sells = int(t1.get("buys", 0)), int(t1.get("sells", 0))
    if buys + sells >= 30:
        skew = abs(buys - sells) / (buys + sells)  # 0 = balanced, 1 = one-sided
        pts = _clamp((skew - 0.25) / 0.55, 0.0, 1.0) * 15.0
        components["imbalance"] = round(pts, 1)
        if skew >= 0.4:
            reasons.append(
                f"one-sided flow: {buys:,} buys vs {sells:,} sells in the last hour"
            )
    else:
        components["imbalance"] = 0.0

    # --- thinness: tiny absolute liquidity --------------------------------
    if 0 < reserve < 20_000:
        pts = _clamp((20_000 - reserve) / 20_000, 0.0, 1.0) * 10.0
        components["thinness"] = round(pts, 1)
        if reserve < 10_000:
            reasons.append(
                f"only ${reserve:,.0f} of liquidity -- thin pool, cheap to move"
            )
    else:
        components["thinness"] = 0.0

    # --- baseline: deviation from the pool's own snapshot history --------
    # The cross-sectional components above judge a pool against all
    # pools; this one judges it against *itself*. A pool whose volume
    # is unremarkable for the market but 8x its own usual level is
    # behaving abnormally, and a pool that quietly lost most of its
    # usual liquidity may be mid-rug. Conservative by design: medians
    # (robust to spikes), a 2x deadband before any points, max 10.
    baseline_pts = 0.0
    if history:
        n = history.get("sightings", 0)

        med_vol = history.get("median_volume_h24", 0.0)
        if med_vol > 0:
            vol_mult = vol24 / med_vol
            baseline_pts += _clamp((vol_mult - 2.0) / 6.0, 0.0, 1.0) * 5.0
            if vol_mult >= 3.0:
                reasons.append(
                    f"24h volume ${vol24:,.0f} is {vol_mult:.1f}x this pool's own "
                    f"typical level (median ${med_vol:,.0f} over its last "
                    f"{n} sightings) -- breaking out vs its own history"
                )

        med_tx = history.get("median_tx_h1", 0)
        if med_tx >= 5:
            tx_mult = tx1 / med_tx
            baseline_pts += _clamp((tx_mult - 2.0) / 6.0, 0.0, 1.0) * 3.0
            if tx_mult >= 3.0 and tx1 >= 30:
                reasons.append(
                    f"{tx1:,} transactions in the last hour is {tx_mult:.1f}x this "
                    f"pool's own typical rate (median {med_tx:,.0f}/h over its "
                    f"last {n} sightings)"
                )

        med_reserve = history.get("median_reserve_usd", 0.0)
        if med_reserve >= 1_000 and 0 < reserve < 0.5 * med_reserve:
            frac = reserve / med_reserve
            baseline_pts += _clamp((0.5 - frac) / 0.4, 0.0, 1.0) * 2.0
            reasons.append(
                f"liquidity fell to {frac:.0%} of this pool's own typical level "
                f"(${reserve:,.0f} vs median ${med_reserve:,.0f}) -- "
                f"possible liquidity pull"
            )
    components["baseline"] = round(baseline_pts, 1)

    total = round(min(sum(components.values()), 100.0), 1)
    return Score(total=total, components=components, reasons=reasons)
