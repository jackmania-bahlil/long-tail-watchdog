"""Pool model and normalization from GeckoTerminal / CoinGecko payloads.

Both the free GeckoTerminal API and the CoinGecko Onchain API return the
same JSON:API-style pool shape, so one normalizer serves both sources.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


def _f(value) -> float:
    """Best-effort float conversion; missing/invalid values become 0.0."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def parse_ts(value) -> datetime | None:
    """Parse an ISO-8601 timestamp (e.g. '2026-12-05T05:20:29Z')."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


@dataclass
class Pool:
    address: str
    name: str
    network: str = "solana"
    created_at: datetime | None = None
    price_usd: float = 0.0
    fdv_usd: float = 0.0
    market_cap_usd: float = 0.0
    reserve_usd: float = 0.0  # liquidity
    volume: dict = field(default_factory=dict)        # window -> USD volume
    price_change: dict = field(default_factory=dict)  # window -> percent
    tx: dict = field(default_factory=dict)            # window -> {buys, sells, buyers, sellers}
    source: str = "unknown"

    def age_hours(self, now: datetime | None = None) -> float | None:
        if self.created_at is None:
            return None
        now = now or datetime.now(timezone.utc)
        return max((now - self.created_at).total_seconds() / 3600.0, 0.0)

    def tx_count(self, window: str) -> int:
        t = self.tx.get(window) or {}
        return int(t.get("buys", 0)) + int(t.get("sells", 0))


def pool_from_attributes(attrs: dict, network: str = "solana", source: str = "unknown") -> Pool:
    """Build a Pool from a GeckoTerminal/CoinGecko pool 'attributes' object."""
    tx = {}
    for window, vals in (attrs.get("transactions") or {}).items():
        if isinstance(vals, dict):
            tx[window] = {
                "buys": int(vals.get("buys", 0) or 0),
                "sells": int(vals.get("sells", 0) or 0),
                "buyers": int(vals.get("buyers", 0) or 0),
                "sellers": int(vals.get("sellers", 0) or 0),
            }
    return Pool(
        address=str(attrs.get("address") or ""),
        name=str(attrs.get("name") or "?"),
        network=network,
        created_at=parse_ts(attrs.get("pool_created_at")),
        price_usd=_f(attrs.get("base_token_price_usd")),
        fdv_usd=_f(attrs.get("fdv_usd")),
        market_cap_usd=_f(attrs.get("market_cap_usd")),
        reserve_usd=_f(attrs.get("reserve_in_usd")),
        volume={k: _f(v) for k, v in (attrs.get("volume_usd") or {}).items()},
        price_change={k: _f(v) for k, v in (attrs.get("price_change_percentage") or {}).items()},
        tx=tx,
        source=source,
    )


def pool_from_api_item(item: dict, network: str = "solana", source: str = "unknown") -> Pool:
    return pool_from_attributes(item.get("attributes") or {}, network=network, source=source)
