"""Static HTML dashboard generated from the alert database.

No server, no JavaScript, no external assets -- one self-contained
HTML file you can open in any browser or attach to a submission.
"""

from __future__ import annotations

import html
from datetime import datetime, timezone

from .db import Store

CSS = """
body { font-family: system-ui, -apple-system, sans-serif; margin: 2rem auto;
       max-width: 960px; padding: 0 1rem; background: #0b0e14; color: #e6e6e6;
       line-height: 1.55; }
h1 { font-size: 1.5rem; } .sub { color: #8b93a7; margin-bottom: 0.4rem; }
.legend { color: #8b93a7; font-size: 0.85rem; margin-bottom: 1.5rem; }
.stats { display: flex; gap: 1rem; margin-bottom: 1.5rem; flex-wrap: wrap; }
.stat { background: #151a26; border: 1px solid #232a3d; border-radius: 8px;
        padding: 0.8rem 1.2rem; } .stat b { font-size: 1.4rem; display: block; }
.card { background: #151a26; border: 1px solid #232a3d; border-radius: 8px;
        padding: 1rem 1.2rem; margin-bottom: 0.8rem; }
.card h3 { margin: 0 0 0.4rem; font-size: 1.05rem; }
.badge { float: right; font-weight: 700; padding: 0.15rem 0.6rem;
         border-radius: 999px; color: #0b0e14; }
.hot { background: #ff5d5d; } .warm { background: #ffb84d; }
.addr { color: #8b93a7; font-family: monospace; font-size: 0.8rem; word-break: break-all; }
.meta { color: #aab2c5; font-size: 0.9rem; margin: 0.3rem 0; }
.up { color: #5dc97e; } .down { color: #ff7b7b; }
ul { margin: 0.4rem 0 0; padding-left: 1.2rem; } li { margin: 0.2rem 0; }
.empty { color: #8b93a7; } footer { color: #5b6376; font-size: 0.8rem; margin-top: 2rem; }
"""


def _badge(score: float) -> str:
    cls = "hot" if score >= 75 else "warm"
    return f'<span class="badge {cls}">{score:.0f}/100</span>'


def generate_dashboard(store: Store, limit: int = 50) -> str:
    alerts = store.latest_alerts(limit=limit)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    today_count = len(store.alerts_for_date(today))
    scanned_today = store.snapshot_count_for_date(today)

    cards = []
    for a in alerts:
        reasons = "".join(f"<li>{html.escape(r)}</li>" for r in a["reasons"])
        chg = a["price_change_h1"] or 0.0
        chg_cls = "up" if chg >= 0 else "down"
        cards.append(
            f'<div class="card">{_badge(a["score"])}'
            f"<h3>{html.escape(a['name'] or '?')}</h3>"
            f'<div class="addr">{html.escape(a["address"] or "")} &middot; '
            f"{html.escape((a['created_at'] or '')[:19].replace('T', ' '))} UTC</div>"
            f'<div class="meta">liquidity ${a["reserve_usd"]:,.0f} &middot; '
            f"24h volume ${a['volume_h24']:,.0f} &middot; "
            f'1h change <span class="{chg_cls}">{chg:+.1f}%</span></div>'
            f"<ul>{reasons}</ul></div>"
        )
    body = "\n".join(cards) if cards else '<p class="empty">No alerts yet. Run the agent first.</p>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Long-Tail Watchdog -- Dashboard</title>
<style>{CSS}</style>
</head>
<body>
<h1>&#128021; Long-Tail Watchdog</h1>
<div class="sub">Solana long-tail anomaly alerts &middot; generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}</div>
<div class="legend">Score badges: <b>75+</b> strong anomaly, <b>55&ndash;74</b> worth a look. Every alert lists the signals that fired.</div>
<div class="stats">
  <div class="stat"><b>{len(alerts)}</b>alerts shown</div>
  <div class="stat"><b>{today_count}</b>alerts today</div>
  <div class="stat"><b>{scanned_today}</b>pools scanned today</div>
</div>
{body}
<footer>Heuristic anomaly signals from CoinGecko onchain data (CoinGecko Onchain API / GeckoTerminal). Data powered by CoinGecko. Not financial advice.</footer>
</body>
</html>
"""
