"""Long-Tail Watchdog: an AI agent that watches Solana's long tail.

Monitors CoinGecko onchain data (via GeckoTerminal's free API, or the
CoinGecko API when an Analyst key is available) for new / small-cap
Solana pools, scores them for anomalous activity, and produces alerts,
a daily summary, and a static dashboard.
"""

__version__ = "0.1.0"
