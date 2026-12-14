"""Command line interface.

Usage:
  python -m longtail demo                 # offline pipeline run on fixtures
  python -m longtail live [--cycles N]    # live polling (GeckoTerminal,
                                          # or CoinGecko if COINGECKO_API_KEY set)
  python -m longtail summary [--date YYYY-MM-DD] [--db PATH]
  python -m longtail dashboard [--db PATH]

Demo and live runs also (re)generate out/summary.md and out/dashboard.html.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .agent import run_cycle, run_live
from .dashboard import generate_dashboard
from .datasource import FixtureSource, get_source
from .db import Store
from .scoring import DEFAULT_THRESHOLD
from .summary import generate_summary

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "watchdog.db"
DEMO_DB = ROOT / "data" / "demo.db"
OUT_DIR = ROOT / "out"


def _write_outputs(store: Store, out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = out_dir / "summary.md"
    dashboard_path = out_dir / "dashboard.html"
    summary_path.write_text(generate_summary(store), encoding="utf-8")
    dashboard_path.write_text(generate_dashboard(store), encoding="utf-8")
    return summary_path, dashboard_path


def cmd_demo(args) -> int:
    store = Store(args.db or DEMO_DB)
    try:
        result = run_cycle(FixtureSource(), store, threshold=args.threshold, limit=50)
        print(
            f"demo cycle: source={result.source_name} pools={result.pools_seen} "
            f"new_alerts={len(result.alerts)}"
        )
        s, d = _write_outputs(store)
        print(f"summary -> {s}")
        print(f"dashboard -> {d}")
    finally:
        store.close()
    return 0


def cmd_live(args) -> int:
    store = Store(args.db or DEFAULT_DB)
    try:
        source = get_source()
        run_live(
            source, store,
            cycles=args.cycles,
            interval_seconds=args.interval,
            threshold=args.threshold,
            limit=args.limit,
        )
        s, d = _write_outputs(store)
        print(f"summary -> {s}")
        print(f"dashboard -> {d}")
    finally:
        store.close()
    return 0


def cmd_summary(args) -> int:
    store = Store(args.db or DEFAULT_DB)
    try:
        print(generate_summary(store, date_str=args.date))
    finally:
        store.close()
    return 0


def cmd_dashboard(args) -> int:
    store = Store(args.db or DEFAULT_DB)
    try:
        out = Path(args.out) if args.out else OUT_DIR / "dashboard.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(generate_dashboard(store), encoding="utf-8")
        print(f"dashboard -> {out}")
    finally:
        store.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="longtail", description="Long-Tail Watchdog agent")
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="run the full pipeline once on recorded fixture data (offline)")
    p_demo.add_argument("--db", help="SQLite path (default: data/demo.db)")
    p_demo.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    p_demo.set_defaults(func=cmd_demo)

    p_live = sub.add_parser("live", help="poll live CoinGecko/GeckoTerminal data")
    p_live.add_argument("--db", help="SQLite path (default: data/watchdog.db)")
    p_live.add_argument("--cycles", type=int, default=1)
    p_live.add_argument("--interval", type=int, default=300, help="seconds between cycles")
    p_live.add_argument("--limit", type=int, default=20, help="pools per feed")
    p_live.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    p_live.set_defaults(func=cmd_live)

    p_sum = sub.add_parser("summary", help="print the daily Markdown summary")
    p_sum.add_argument("--db")
    p_sum.add_argument("--date", help="YYYY-MM-DD (default: today, UTC)")
    p_sum.set_defaults(func=cmd_summary)

    p_dash = sub.add_parser("dashboard", help="regenerate the static HTML dashboard")
    p_dash.add_argument("--db")
    p_dash.add_argument("--out", help="output HTML path")
    p_dash.set_defaults(func=cmd_dashboard)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
