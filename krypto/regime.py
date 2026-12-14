"""REGIME. SOL/ETH og bredden i de sete mønter. Ingen BNB-felt, ingen median_m5."""
from __future__ import annotations

import statistics

from .state import now

LABELS = [(30, "kold"), (45, "kølig"), (60, "neutral"), (75, "varm"), (101, "hed")]


def label(score):
    for limit, name in LABELS:
        if score < limit:
            return name
    return "hed"


def update(st, markets, cfg, client):
    regime = st.setdefault("regime", {})
    if now() - regime.get("cg_ts", 0) > cfg.regime_cache_min * 60:
        try:
            prices = client.coingecko(cfg)
            regime["sol"] = round(prices["solana"]["usd_24h_change"], 2)
            regime["eth"] = round(prices["ethereum"]["usd_24h_change"], 2)
            regime["sol_usd"] = prices["solana"]["usd"]
            regime["cg_ts"] = now()
            regime.pop("cg_err", None)
        except Exception as exc:  # noqa: BLE001
            regime["cg_err"] = str(exc)[:80]
    rows = [m for m in markets.values() if m.get("kind", "dex") == "dex" and m.get("liq", 0) >= 10000 and "ch_h1" in m]
    if rows:
        regime["breadth"] = round(sum(1 for m in rows if m["ch_h1"] > 0) / len(rows), 3)
        regime["median_h1"] = round(statistics.median(m["ch_h1"] for m in rows), 2)
        regime["active"] = sum(1 for m in rows if m.get("vol_m5", 0) >= 1000)
        regime["n"] = len(rows)
    majors = [x for x in (regime.get("sol"), regime.get("eth")) if x is not None]
    major = sum(majors) / len(majors) if majors else 0.0
    score = (
        50
        + 2.0 * max(-10, min(10, major))
        + 60 * (regime.get("breadth", 0.5) - 0.5)
        + 1.5 * max(-8, min(8, regime.get("median_h1", 0) / 2))
        + (5 if regime.get("active", 0) >= 25 else 0)
    )
    regime["score"] = round(max(0, min(100, score)), 1)
    regime["label"] = label(regime["score"])
    regime["mult"] = round(0.5 + regime["score"] / 100 * 0.8, 2)
    hist = st.setdefault("regime_hist", [])
    hist.append([round(now()), regime["score"]])
    del hist[:-300]
    return regime


def text(regime):
    if not regime:
        return "ukendt"
    return (
        f"{regime.get('label', '?')} {regime.get('score', 0):.0f}/100 · "
        f"SOL {regime.get('sol', 0):+.1f}% ETH {regime.get('eth', 0):+.1f}% (24t) · "
        f"bredde {(regime.get('breadth') or 0) * 100:.0f}% grønne (1t)"
    )
