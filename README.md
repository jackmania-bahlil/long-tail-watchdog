# Long-Tail Watchdog 🐕

An AI agent that watches Solana's **long tail** — the thousands of new,
tiny, barely-liquid token pools created every day — and flags the ones
behaving abnormally: volume spikes, liquidity jumps or collapses,
transaction surges, one-sided flow. It turns raw CoinGecko onchain data
into a short list of alerts a human can actually review, each with a
score and plain-language reasons.

Built for the **Superteam Earn "Long Tail" hackathon (CoinGecko ×
Superteam), AI Agents track**.

## Screenshots

The static dashboard the agent generates from its live database — every
alert shows its score and the plain-language signals that fired:

![Watchdog dashboard — alert list](docs/images/dashboard-top.png)

![Watchdog dashboard — alert detail](docs/images/dashboard-alerts.png)

Full page: [docs/images/dashboard-full.png](docs/images/dashboard-full.png)

## Why

Almost all attention and tooling goes to large-cap tokens. The long tail
is where manipulation, rug pulls, and genuine early breakouts all show up
first — and where nobody is watching systematically. The Watchdog polls
the newest and trending Solana pools, scores every one against
transparent anomaly rules, and only bothers a human when several signals
fire together.

## How it maps to the AI Agents track

| Agent stage | What the Watchdog does |
|---|---|
| **Research** | Pulls new + trending Solana pools from CoinGecko onchain data |
| **Monitor** | Polls on an interval; snapshots every pool to SQLite, building a per-pool history |
| **Decide** | Scores each pool 0–100 with a transparent, weighted anomaly model — cross-sectional signals plus deviation from the pool's own history; pools ≥ threshold (default 55) that pass the calibration gate qualify |
| **Act** | Emits structured alerts, de-duplicated per pool, and publishes a daily summary + dashboard |

## Anomaly score (0–100, fully explainable)

| Component | Max | Signal |
|---|---|---|
| Turnover | 30 | 24h volume relative to the pool's liquidity |
| Tx intensity | 25 | Last-hour tx rate vs the pool's own 24h average rate, gated by absolute count |
| Momentum | 20 | Absolute 1h price change |
| Imbalance | 15 | Buy/sell skew in the last hour |
| Thinness | 10 | Very low absolute liquidity (cheap to manipulate) |
| Baseline | 10 | Deviation from the pool's **own snapshot history**: current 24h volume / last-hour tx far above the pool's median level, or liquidity far below it |

Every alert carries the reasons that fired, e.g. *"24h volume $268,500 is
63.9x the pool's liquidity ($4,200)"* or *"24h volume $400,000 is 10.0x
this pool's own typical level (median $40,000 over its last 20
sightings)"* — never a bare number.

Notes on the model:

- The five original components keep their weights, so scores stay
  comparable across the whole collected history. The baseline component
  only *adds* (max +10) and the total is clamped to 100.
- The baseline needs at least 3 prior snapshots of the same pool, so it
  fires mainly on persistent (mostly trending) pools — exactly the ones
  with a meaningful "normal" to deviate from. Pools scored without
  history (offline demo, tests) are unaffected.
- **Calibration gate (alerting only, scores unchanged):** a pool does
  not alert if it has *already crashed* (1h price change ≤ −80%) or has
  under $100 of liquidity. See "Calibration notes" below.

## How CoinGecko API is used

CoinGecko is the project's data backbone, in two interchangeable forms
behind one `DataSource` interface:

- **CoinGecko Onchain API (Analyst plan)** — the primary source whenever
  the `COINGECKO_API_KEY` environment variable is set. The agent calls
  the Pro API (`https://pro-api.coingecko.com/api/v3/onchain`) with the
  key in the `x-cg-pro-api-key` header, hitting:
  - `GET /networks/solana/new_pools` — most recently created Solana pools
  - `GET /networks/solana/trending_pools` — currently trending Solana pools

  From each pool it uses the JSON:API attributes: USD price, FDV,
  reserve (liquidity), per-window volume, per-window price-change
  percentages, and per-window transaction counts (buys/sells/buyers/
  sellers), plus the pool creation timestamp.
- **GeckoTerminal API** (CoinGecko's free onchain API, no key) — the
  default when no key is set, and the automatic fallback: any CoinGecko
  request failure transparently retries against GeckoTerminal, which
  returns the same pool shape, so one normalizer serves both.
- **Fixture source** — recorded pools for the offline demo and tests.

The hackathon's complimentary Analyst key is used for the live
collection that produced the calibration dataset (over 8,500 snapshots
of Solana pools collected hourly since 5 Dec 2026, and still growing).

## How Solana is used

- **Solana is the only network watched.** Every query is scoped to
  `network=solana`; the pools are Solana AMM/DEX pools (Raydium, Orca,
  Pump.fun and others as covered by CoinGecko's Solana index), identified
  by their Solana pool addresses.
- Each pool's base token is a Solana token; prices, FDV, liquidity and
  volumes are the pool's on-chain market data as indexed by CoinGecko.
- Pool age (from the on-chain creation timestamp) feeds the scoring
  context — a transaction surge in a pool that is 0.0 hours old reads
  very differently from one in an established pool.
- The agent is read-only by design: it observes Solana market data
  through CoinGecko's API. It holds no wallet, signs nothing, and never
  transacts — it is a scout, not a trader.

## Setup

Python 3.10+, **standard library only** — nothing to install
(`requirements.txt` is intentionally empty of dependencies).

```bash
# Optional but recommended: enable the CoinGecko Onchain API source.
cp .env.example .env        # then put your Analyst/Pro key in .env
set -a; . ./.env; set +a    # load it into the environment
```

Without a key the agent simply uses the free GeckoTerminal API.

## CLI commands

```bash
# Self-test (scoring behaviour on recorded fixtures) -- expect 4/4
python tests/test_scoring.py

# Offline demo: full pipeline on recorded fixture data
python -m longtail demo
#   -> prints alert lines, writes out/summary.md and out/dashboard.html

# Live run: one polling cycle against live data
python -m longtail live --cycles 1

# Live monitoring: poll every 5 minutes, 12 cycles
python -m longtail live --cycles 12 --interval 300

# Regenerate outputs from the database at any time
python -m longtail summary            # Markdown daily summary to stdout
python -m longtail dashboard          # static HTML -> out/dashboard.html
```

Open `out/dashboard.html` in any browser — it is a single self-contained
file (no server, no JavaScript, no external assets).

## Architecture

```
longtail/
  models.py      Pool dataclass + normalization of the shared
                 GeckoTerminal/CoinGecko JSON:API pool shape
  datasource.py  DataSource interface; GeckoTerminal, CoinGecko
                 (env key, fallback-wrapped), and Fixture sources
  scoring.py     Transparent weighted anomaly scorer with reasons,
                 incl. the per-pool history-baseline component
  db.py          SQLite store: pool snapshots + alerts; per-pool
                 history stats (medians over prior snapshots)
  agent.py       One cycle: research -> monitor -> decide -> act;
                 history-aware scoring + the calibration alert gate
  summary.py     Daily Markdown summary from the DB
  dashboard.py   Static HTML dashboard from the DB
  fixtures.py    Recorded pools (live capture 2026-12-05 + two crafted
                 pools the self-test pins behaviour on)
  cli.py         demo / live / summary / dashboard commands
tests/
  test_scoring.py  Self-test (also pytest-compatible)
data/              SQLite databases (demo.db, watchdog.db) at runtime
out/               Generated summary.md and dashboard.html
```

## Calibration notes

After two days of hourly live collection (2,040 snapshots, 1,069
distinct pools, 5–7 Dec 2026), a review of the 25 alerts raised at
threshold 55 found a composition problem: **64% were pools that had
already crashed** (1h change ≤ −90%) — the "alert" arrived after the
event, not before it — and most had under $200 of liquidity, where the
thinness and turnover components fire almost for free. Only 3 of 25 were
the early-breakout up-movers the agent exists to catch.

Fix (applied 7 Dec, alerting layer only — scores deliberately unchanged
so the stored history stays comparable): do not alert on pools with a
1h price change ≤ −80%, and require ≥ $100 of liquidity to alert.
Replayed on the stored data, the gate cuts the 25 alerts to 5, all live
anomalies (up-movers and transaction surges), and the surviving alerts'
median liquidity rises from ~$80 to ~$3,400. Full analysis:
`CALIBRATION-2026-12-07.md`.

On 8 Dec the scorer gained the per-pool **baseline** component described
above, so persistent pools are now also judged against their own
history, not only against the market cross-section.

## Status (14 Dec 2026)

Working end-to-end and collecting live: hourly polling since 5 Dec
(8,560 snapshots across 4,414 distinct pools, 61 alerts as of the
08:18 WITA cycle on 14 Dec), scoring with history baselines,
calibration gate active, persistence, daily summary, static dashboard,
offline demo, self-tests 4/4 (re-verified 14 Dec). Final packaging
(public repo + demo video) is under way ahead of the
16 Dec 07:59 WITA submission deadline.

## Attribution

Market data by **CoinGecko** — via the CoinGecko Onchain API and the
GeckoTerminal API. This project was built for the Superteam Earn
"Long Tail" hackathon (CoinGecko × Superteam).

*Heuristic anomaly signals — not financial advice.*
