"""Egenkapital pr. papirkonto. Shorts er simulerede og indgår i værdien."""
from __future__ import annotations

import csv

from . import config
from .state import fmt_ts, now


def new_account(name, balance):
    bal = float(balance)
    return {
        "name": name,
        "cash": bal,
        "positions": [],
        "wins": 0,
        "losses": 0,
        "realized_pnl": 0.0,
        "fees_paid": 0.0,
        "slip_cost": 0.0,
        "trades_closed": 0,
        "peak_equity": bal,
        "day": None,
        "day_start_equity": bal,
        "risk_block": None,
        "cooldowns": {},
        "next_id": 1,
        "results": [],
        "closed": [],
        "evaluations": [],
        "curve": [round(bal, 2)],
        "equity_last": bal,
        "entries_skipped": 0,
    }


def position_value(pos):
    px = pos.get("last_price") or pos["entry_price"]
    if pos.get("side") == "short":
        fee_left = pos.get("entry_fee", 0.0)
        return pos["cost_open"] - fee_left + pos["qty"] * (pos["entry_price"] - px)
    return pos["qty"] * px


def account_equity(acct):
    return acct["cash"] + sum(position_value(p) for p in acct["positions"])


def update(st, label):
    """Skriver equity.csv (LIVE) og curves.csv (alle konti) og opdaterer kurven."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    names = list(st["accounts"])
    vals = {}
    for name, acct in st["accounts"].items():
        eq = account_equity(acct)
        acct["peak_equity"] = max(acct.get("peak_equity") or eq, eq)
        acct["equity_last"] = eq
        curve = acct.setdefault("curve", [])
        curve.append(round(eq, 2))
        del curve[:-120]
        vals[name] = eq
    live = st["accounts"]["live"]
    eq_path = config.DATA_DIR / "equity.csv"
    new = not eq_path.exists()
    with eq_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if new:
            writer.writerow(["ts", "time", "equity", "cash", "open_value", "open_positions", "realized_pnl", "event"])
        writer.writerow([
            f"{now():.0f}", fmt_ts(), f"{vals['live']:.2f}", f"{live['cash']:.2f}",
            f"{vals['live'] - live['cash']:.2f}", len(live["positions"]),
            f"{live['realized_pnl']:.2f}", label,
        ])
    curves = config.DATA_DIR / "curves.csv"
    new = not curves.exists()
    with curves.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if new:
            writer.writerow(["ts"] + names)
        writer.writerow([f"{now():.0f}"] + [f"{vals[n]:.2f}" for n in names])
    return vals
