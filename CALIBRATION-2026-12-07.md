# Long-Tail Watchdog — Calibration check, 7 Dec 2026 (15:14 WITA)

Two days of hourly live collection (5–7 Dec) is enough for a first
calibration pass. The collector is healthy; the scorer has one clear
composition problem, and a one-line-class fix for it tests well on the
real data already collected.

## What was checked

- Source: `data/watchdog.db`, read-only queries, 7 Dec 2026 ~15:14 WITA.
- Window: snapshots 2026-12-05T05:25Z → 2026-12-07T06:18Z (~2 days).
- Volume: **2,040 snapshots, 1,069 distinct pools**, 40 pools per hourly
  cycle, source=coingecko. Latest summary/dashboard regenerated
  2026-12-07T06:18Z by the hourly cron (healthy).
- Alerts so far: **25** at the current threshold (score ≥ 55).

## Score distribution (all snapshots)

- Median 16.8 · p90 33.6 · p95 38.3 · p99 56.0
- score ≥ 40: 81 (4.0%) · ≥ 50: 36 (1.8%) · ≥ 55: 25 (1.2%) ·
  ≥ 60: 10 (0.5%) · ≥ 65: 3 (0.1%)
- The threshold rate is fine (about 1 alert per ~80 snapshots). The
  composition is the problem, not the rate.

## The problem: most alerts are already-dead pools

Of the 25 alerts at threshold 55:

- **16/25 (64%) have a 1h price change ≤ −90%** — the pool already
  crashed; the "alert" arrives after the event, not before it.
- **19/25 have liquidity < $200; 20/25 max out thinness (≥ 9.5/10).**
  Tiny dead pools score 55+ almost for free: thinness 10 + turnover ~30
  (tiny volume vs tiny liquidity) + momentum ~9 (the crash itself).
- Only **3/25 are up-movers (1h ≥ +20%)** — the early-breakout cases
  the agent is supposed to catch.
- Today's 4 alerts show the same pattern: $GOAT (liq $10, −99.5%),
  thicc ($72, −98%), FUCK ($128, −94%) — all corpses. Only FUNDFORK
  (tx surge, 399 tx/h, −6.7%) looks like a live anomaly.

## Fix tested on the stored data (simulation, no code changed)

Rule A — **do not alert on pools with 1h price change ≤ −80%**
("already crashed, not an early warning"; keep the snapshot and score
for history):

- 25 → **6 alerts, 0 crashed, 3 up-movers**, median liquidity $3,423
  (vs ~$80 before).
- Survivors look like real anomalies: Pinu +317%, Cat +301%,
  QAURA ($1.35M 24h volume, 10,368 tx/h), AU79, Grinch +59%,
  FUNDFORK (tx surge).
- Rule D (threshold 60 + the same exclusion): 4 alerts, same quality.

Caveat: survivor "Pinu / SOL" (score 75.6, +317%) has reserve_usd = 0
— reserve data can be zero/stale, so the turnover component needs a
liquidity > 0 guard alongside this fix.

## Proposed change (for the build window, 6–13 Dec)

In the alerting step (agent.py, where alerts are emitted — not in the
scorer itself, so scores stay comparable): skip alert emission when
`price_change_h1 <= -80`, and skip/guard when `reserve_usd` is 0 or
missing. Then re-run the self-test (must stay 4/4) and the offline demo,
and re-check the alert mix after a few more days of collection.

This does not change the demo-video plan (record 14–15 Dec from the
final version) or the submission (due **16 Dec 07:59 WITA**, public
GitHub repo + demo video ≤ 3 min + README).

## Still open — needs Ardin

**GitHub account:** submission requires a public GitHub repo. Still
unanswered whether Ardin has a GitHub account (open since 5 Dec).
If he has one, the repo can be created under it; if not, one must be
created (or the repo published another way) before 14–15 Dec — this is
the only known blocker for submission, and it is entirely in his hands.
