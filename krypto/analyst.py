"""ANALYTIKER. Én kategori og én sætning pr. lukket handel."""
from __future__ import annotations

import json

from . import config, logger
from .riskguard import profit_factor
from .state import fmt_ts, now
from .text import num, usd

LABELS = {
    "mellem": "Mellem-pool-trend",
    "dyk": "Dyk i optrend",
    "trend": "Trend-følger",
    "live": "LIVE",
    "polymarket": "Polymarket",
}

LOSS = [
    "stop ramt efter rug/likviditetsdræn",
    "stop ramt da regimet vendte",
    "forkert indgang",
    "gebyr/slippage spiste edgen",
    "timeout/flad",
    "Vagten/risikovagt lukkede",
]
WINS = ["mål ramt", "trailing-gevinst", "delvis mål + breakeven", "timeout med plus"]
_RANK = {"kold": 0, "kølig": 1, "neutral": 2, "varm": 3, "hed": 4}


def _reason(trade):
    return (trade.get("exit_reason") or "").lower()


def _regime_turned(trade):
    entry = _RANK.get(trade.get("regime_entry"))
    exit_ = _RANK.get(trade.get("regime_exit"))
    if entry is None or exit_ is None:
        return False
    if trade.get("side") == "short":
        return exit_ >= entry + 1
    return exit_ <= entry - 1


def categorize(trade):
    """Returnerer (kategori, én sætning)."""
    reason = _reason(trade)
    pnl = float(trade.get("pnl_usd") or 0)
    pct = float(trade.get("pnl_pct") or 0)
    mfe = float(trade.get("mfe_pct") or 0)
    mae = float(trade.get("mae_pct") or 0)
    sl = float(trade.get("sl_pct") or 8)
    symbol = trade.get("symbol") or "?"
    win = pnl > 0
    if "likviditet" in reason or "rug" in reason:
        cat = "stop ramt efter rug/likviditetsdræn"
    elif any(word in reason for word in ("manuel", "risikovagt", "vagt-stop", "vagten")):
        cat = "Vagten/risikovagt lukkede"
    elif win and "trailing" in reason:
        cat = "trailing-gevinst"
    elif win and ("breakeven" in reason or (trade.get("partials") and "stop" in reason and "stop-loss" not in reason)):
        cat = "delvis mål + breakeven"
    elif win and "mål" in reason:
        cat = "mål ramt"
    elif win and any(word in reason for word in ("tids-stop", "theta", "kurs mangler")):
        cat = "timeout med plus"
    elif (not win) and "stop-loss" in reason and _regime_turned(trade):
        cat = "stop ramt da regimet vendte"
    elif (not win) and "stop-loss" in reason and mfe < max(1.0, sl * 0.25) and mae <= -sl * 0.8:
        cat = "forkert indgang"
    elif (not win) and any(word in reason for word in ("tids-stop", "theta", "kurs mangler")) and abs(pct) <= 2:
        cat = "gebyr/slippage spiste edgen"
    elif (not win) and any(word in reason for word in ("tids-stop", "theta", "kurs mangler")):
        cat = "timeout/flad"
    elif (not win) and abs(pct) <= 2 and mfe < 2 and mae > -3:
        cat = "gebyr/slippage spiste edgen"
    elif win and mfe >= float(trade.get("tp_pct") or 8) * 0.8:
        cat = "mål ramt"
    elif win:
        cat = "timeout med plus"
    elif "stop" in reason:
        cat = "forkert indgang"
    else:
        cat = "timeout/flad"
    fact = (
        f"{symbol} {trade.get('side') or 'long'}: {cat}, "
        f"resultat {usd(pnl)} ({num(pct)}%), MFE {num(mfe)}%, MAE {num(mae)}%."
    )
    return cat, fact


def record_trade(trade):
    category, fact = categorize(trade)
    row = {
        "ts": now(),
        "time": fmt_ts(),
        "strategy": trade.get("strategy"),
        "symbol": trade.get("symbol"),
        "side": trade.get("side"),
        "entry": trade.get("entry"),
        "exit": trade.get("exit"),
        "pnl_usd": round(float(trade.get("pnl_usd") or 0), 4),
        "pnl_pct": round(float(trade.get("pnl_pct") or 0), 2),
        "hold_min": round(float(trade.get("hold_min") or 0), 2),
        "mfe_pct": trade.get("mfe_pct"),
        "mae_pct": trade.get("mae_pct"),
        "regime_entry": trade.get("regime_entry"),
        "regime_exit": trade.get("regime_exit"),
        "category": category,
        "fact": fact,
        "mode": trade.get("mode") or "shadow",
    }
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with (config.DATA_DIR / "analysis.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    logger.event(
        "ANALYTIKER", category, fact,
        coin=row["symbol"] or "—", mode=row["mode"], strategy=row["strategy"],
        symbol=row["symbol"], reason=fact,
    )
    return row


def load_rows():
    path = config.DATA_DIR / "analysis.jsonl"
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def _label(name, arms=None):
    if arms and name in arms:
        return arms[name].label
    return LABELS.get(name, name)


def write_rapport(window=None, path=None):
    rows = load_rows()
    cfg = config.load()
    lines = ["# Papir-rapport", ""]
    start = (window or {}).get("test_start") or "endnu ikke sat"
    end = (window or {}).get("test_end") or cfg.test_end
    lines.append(f"TEST_START: {start}")
    lines.append(f"TEST_END: {end}")
    lines.append("")
    lines.append("Kun papirpenge. Polymarket er slukket.")
    lines.append("")
    lines.append("## Strategier")
    lines.append("")
    lines.append("| Strategi | Handler | Gevinst % | Profitfaktor | Netto |")
    lines.append("| --- | ---: | ---: | ---: | ---: |")
    names = [n for n in cfg.allowed_strategies if n in cfg.arms]
    for row in rows:
        if row.get("strategy") not in names:
            names.append(row.get("strategy"))
    if not names:
        lines.append("| ingen lukkede handler | 0 | — | — | $0,00 |")
    for name in names:
        group = [r for r in rows if r.get("strategy") == name]
        pnls = [r["pnl_usd"] for r in group]
        wins = sum(1 for x in pnls if x > 0)
        rate = wins / len(group) * 100 if group else 0
        pf = profit_factor(pnls)
        pf_txt = "ingen tab" if pf == float("inf") else num(pf, 2)
        lines.append(
            f"| {_label(name, cfg.arms)} | {len(group)} | {num(rate, 0)}% | {pf_txt} | {usd(sum(pnls))} |"
        )
    lines.append("")

    def section(title, wanted, positive):
        lines.append(f"## {title}")
        lines.append("")
        buckets = {}
        for row in rows:
            if (row["pnl_usd"] > 0) != positive:
                continue
            buckets.setdefault(row["category"], []).append(row)
        if not buckets:
            lines.append("Ingen.")
            lines.append("")
            return
        ordered = sorted(buckets, key=lambda k: abs(sum(r["pnl_usd"] for r in buckets[k])), reverse=True)
        for cat in ordered:
            group = buckets[cat]
            lines.append(f"### {cat}")
            lines.append("")
            lines.append(f"{len(group)} handler, sum {usd(sum(r['pnl_usd'] for r in group))}.")
            lines.append("")
            for row in group[:3]:
                lines.append(f"- {row['fact']}")
            lines.append("")

    section("Gevinster", WINS, True)
    section("Tab", LOSS, False)
    text = "\n".join(lines).rstrip() + "\n"
    target = path or (config.DATA_DIR / "rapport.md")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return text
