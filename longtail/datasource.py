"""Data sources behind one interface.

Every source returns ``list[Pool]`` from two calls:

- ``new_pools(limit)``      -- most recently created pools on Solana
- ``trending_pools(limit)`` -- currently trending pools on Solana

Sources:

- ``GeckoTerminalSource`` -- free GeckoTerminal API, no key required.
  This is the default and the fallback.
- ``CoinGeckoSource`` -- CoinGecko Onchain API (the hackathon's free
  Analyst key). Used automatically when ``COINGECKO_API_KEY`` is set in
  the environment; any failure falls back to GeckoTerminal.
- ``FixtureSource`` -- recorded data for the offline demo and tests.

``get_source()`` is the factory the agent uses; it wires the fallback
chain so callers never care which backend answered.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from abc import ABC, abstractmethod

from .fixtures import FIXTURE_POOLS
from .models import Pool, pool_from_api_item, pool_from_attributes

GECKOTERMINAL_BASE = "https://api.geckoterminal.com/api/v2"
COINGECKO_BASE = "https://pro-api.coingecko.com/api/v3"
USER_AGENT = "long-tail-watchdog/0.1 (+superteam-long-tail-hackathon)"
TIMEOUT = 20


class DataSourceError(Exception):
    pass


def _get_json(url: str, headers: dict | None = None) -> dict:
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT, **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        raise DataSourceError(f"HTTP {e.code} from {url}") from e
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise DataSourceError(f"request failed for {url}: {e}") from e


class DataSource(ABC):
    name = "abstract"

    @abstractmethod
    def new_pools(self, limit: int = 20, network: str = "solana") -> list[Pool]:
        ...

    @abstractmethod
    def trending_pools(self, limit: int = 20, network: str = "solana") -> list[Pool]:
        ...


class _JsonApiSource(DataSource):
    """Shared logic for the two JSON:API-shaped HTTP sources."""

    base = ""
    headers: dict = {}

    def _fetch(self, path: str, limit: int, network: str) -> list[Pool]:
        payload = _get_json(f"{self.base}{path}", headers=self.headers)
        items = payload.get("data") or []
        pools = [pool_from_api_item(it, network=network, source=self.name) for it in items]
        return [p for p in pools if p.address][:limit]

    def new_pools(self, limit: int = 20, network: str = "solana") -> list[Pool]:
        return self._fetch(f"/networks/{network}/new_pools", limit, network)

    def trending_pools(self, limit: int = 20, network: str = "solana") -> list[Pool]:
        return self._fetch(f"/networks/{network}/trending_pools", limit, network)


class GeckoTerminalSource(_JsonApiSource):
    name = "geckoterminal"
    base = GECKOTERMINAL_BASE


class CoinGeckoSource(_JsonApiSource):
    """CoinGecko Onchain API using an Analyst (Pro) key from the env."""

    name = "coingecko"
    base = COINGECKO_BASE + "/onchain"

    def __init__(self, api_key: str):
        if not api_key:
            raise DataSourceError("COINGECKO_API_KEY is empty")
        self.headers = {"x-cg-pro-api-key": api_key}


class FixtureSource(DataSource):
    """Recorded pools for the offline demo and the self-test."""

    name = "fixture"

    def _all(self, limit: int) -> list[Pool]:
        return [pool_from_attributes(a, source=self.name) for a in FIXTURE_POOLS][:limit]

    def new_pools(self, limit: int = 20, network: str = "solana") -> list[Pool]:
        return self._all(limit)

    def trending_pools(self, limit: int = 20, network: str = "solana") -> list[Pool]:
        # Fixtures are a single recorded snapshot; trending returns the same
        # set and the agent de-duplicates by address.
        return self._all(limit)


class FallbackSource(DataSource):
    """Try the primary source; on any error, use the fallback and note it."""

    def __init__(self, primary: DataSource, fallback: DataSource):
        self.primary = primary
        self.fallback = fallback
        self.name = primary.name
        self.last_fell_back = False

    def _call(self, method: str, limit: int, network: str) -> list[Pool]:
        try:
            result = getattr(self.primary, method)(limit=limit, network=network)
            self.last_fell_back = False
            return result
        except DataSourceError:
            self.last_fell_back = True
            self.name = self.fallback.name
            return getattr(self.fallback, method)(limit=limit, network=network)

    def new_pools(self, limit: int = 20, network: str = "solana") -> list[Pool]:
        return self._call("new_pools", limit, network)

    def trending_pools(self, limit: int = 20, network: str = "solana") -> list[Pool]:
        return self._call("trending_pools", limit, network)


def get_source() -> DataSource:
    """Factory: CoinGecko (with GeckoTerminal fallback) if a key is set,
    otherwise plain GeckoTerminal."""
    api_key = os.environ.get("COINGECKO_API_KEY", "").strip()
    if api_key:
        return FallbackSource(CoinGeckoSource(api_key), GeckoTerminalSource())
    return GeckoTerminalSource()
