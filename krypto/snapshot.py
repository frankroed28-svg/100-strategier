"""Snapshot til det statiske dashboard."""
from __future__ import annotations

import json

from . import config
from .equity import account_equity
from .riskguard import prelive
from .state import fmt_ts, now


def _dd(curve):
    peak = curve[0] if curve else 0
    worst = 0.0
    for value in curve:
        peak = max(peak, value)
        if peak:
            worst = max(worst, (peak - value) / peak * 100.0)
    return round(worst, 2)


def _positions(acct):
    rows = []
    ts = now()
    for pos in acct["positions"]:
        if pos["side"] == "short":
            pnl = pos["qty"] * (pos["entry_price"] - pos["last_price"])
        else:
            pnl = pos["qty"] * pos["last_price"] - pos["cost_open"]
        rows.append({
            "symbol": pos["symbol"],
            "side": pos["side"],
            "paperShort": bool(pos.get("paper_short")),
            "entry": pos["entry_price"],
            "last": pos["last_price"],
            "stop": pos["sl"],
            "target": pos["tp"],
            "size": round(pos["cost_open"], 2),
            "pnl": round(pnl, 2),
            "ageMin": round((ts - pos["opened"]) / 60, 1),
            "outcome": pos.get("outcome"),
        })
    return rows


def _history(acct):
    rows = []
    for trade in (acct.get("closed") or [])[-8:]:
        rows.append({
            "symbol": trade.get("symbol"),
            "side": trade.get("side"),
            "paperShort": trade.get("code_path") == "papir-short",
            "pnl": trade.get("pnl_usd"),
            "pnlPct": trade.get("pnl_pct"),
            "reason": trade.get("exit_reason"),
            "mfe": trade.get("mfe_pct"),
            "mae": trade.get("mae_pct"),
        })
    return list(reversed(rows))


def build(st, cfg):
    learner = st.get("learner") or {}
    live_arm = learner.get("arm") or cfg.learner_default_arm
    halted = (st.get("guard") or {}).get("halted") or {}
    paused = bool((st.get("control") or {}).get("paused"))
    strategies = []
    total_eq = 0.0
    total_start = 0.0
    today = 0.0
    for name, arm in cfg.arms.items():
        acct = st["accounts"].get(name)
        if acct is None:
            continue
        eq = account_equity(acct)
        start = cfg.balances.get(name, eq)
        pnl = eq - start
        total_eq += eq
        total_start += start
        day_start = acct.get("day_start_equity") or start
        today += eq - day_start
        trades = acct.get("trades_closed") or 0
        wins = acct.get("wins") or 0
        shadow = acct.get("closed") or []
        ok, _why = prelive(shadow, cfg.prelive_min_trades, cfg.prelive_min_pf)
        if name == "polymarket" and not cfg.polymarket_enabled:
            status = "deaktiveret"
        elif name in halted:
            status = "vagt-stop"
        elif paused or acct.get("risk_block"):
            status = "pause"
        elif name == live_arm and ok:
            status = "aktiv"
        else:
            status = "skygge"
        strategies.append({
            "id": name,
            "name": arm.label,
            "family": arm.family,
            "familyLabel": arm.family_label,
            "desc": arm.desc,
            "status": status,
            "enabled": name in set(cfg.allowed_strategies) and (name != "polymarket" or cfg.polymarket_enabled),
            "equity": round(eq, 2),
            "start": round(start, 2),
            "pnl": round(pnl, 2),
            "pnlPct": round(pnl / start * 100, 2) if start else 0,
            "trades": trades,
            "wins": wins,
            "winrate": round(wins / trades * 100) if trades else 0,
            "maxDd": _dd(acct.get("curve") or [start]),
            "curve": acct.get("curve") or [round(start, 2)],
            "positions": _positions(acct),
            "history": _history(acct),
            "riskBlock": acct.get("risk_block"),
            "guardReason": (halted.get(name) or {}).get("reason"),
            "stopPct": arm.sl_pct,
            "targetPct": arm.tp_pct,
            "active": name in set(cfg.allowed_strategies),
        })
    strategies.sort(key=lambda s: s["pnl"], reverse=True)
    prev = st.get("prev_ranks") or {}
    for i, row in enumerate(strategies, start=1):
        old = prev.get(row["id"], i)
        row["rank"] = i
        row["mv"] = old - i
    st["prev_ranks"] = {row["id"]: row["rank"] for row in strategies}
    live = st["accounts"]["live"]
    live_eq = account_equity(live)
    total_eq += live_eq
    total_start += cfg.start_balance_live
    today += live_eq - (live.get("day_start_equity") or cfg.start_balance_live)
    events = []
    path = config.DATA_DIR / "events.jsonl"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines()[-180:]:
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    events.reverse()
    fams = []
    seen = []
    for row in strategies:
        if row["family"] not in seen:
            seen.append(row["family"])
            fams.append({"id": row["family"], "name": row["familyLabel"]})
    return {
        "paper": True,
        "dry": bool(getattr(cfg, "offline", False)),
        "updated": fmt_ts(),
        "ts": now(),
        "equityTotal": round(total_eq, 2),
        "equityLive": round(live_eq, 2),
        "startTotal": round(total_start, 2),
        "pnlTotal": round(total_eq - total_start, 2),
        "pnlToday": round(today, 2),
        "paused": paused,
        "liveFollows": cfg.arms[live_arm].label if live_arm in cfg.arms else live_arm,
        "liveArm": live_arm,
        "regime": {k: (st.get("regime") or {}).get(k) for k in ("score", "label", "sol", "eth", "breadth")},
        "halted": list(halted),
        "polymarketEnabled": bool(cfg.polymarket_enabled),
        "testStart": (st.get("test_window") or {}).get("test_start"),
        "testEnd": (st.get("test_window") or {}).get("test_end") or getattr(cfg, "test_end", None),
        "families": fams,
        "strategies": strategies,
        "events": events,
        "ticks": st.get("ticks") or 0,
    }


def write(st, cfg):
    payload = build(st, cfg)
    text = json.dumps(payload, ensure_ascii=False)
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (config.DATA_DIR / "snapshot.json").write_text(text, encoding="utf-8")
    if config.DATA_DIR.resolve() == (config.ROOT / "data").resolve():
        docs = config.ROOT / "docs"
        docs.mkdir(parents=True, exist_ok=True)
        (docs / "snapshot.json").write_text(text, encoding="utf-8")
    return payload
