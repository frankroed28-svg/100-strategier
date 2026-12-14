"""RISIKOVAGT.

Gælder alle papirkonti:
- daglig tabsgrænse (standard -3 % af dagens start-egenkapital)
- max drawdown (standard -10 % fra toppen) — nye indgange stoppes mens grænsen er brudt

LIVE handler først når strategien (og et setup med nok skyggehandler) har bestået
en skygge-evaluering: mindst N lukkede handler og profitfaktor >= 1,3.

Efter en handel gemmes MFE/MAE (højeste og laveste pris efter indgang), og stop
og mål vurderes.
"""
from __future__ import annotations

import json

from . import config
from .equity import account_equity
from .state import day_key, fmt_ts, now


def profit_factor(pnls):
    gains = sum(x for x in pnls if x > 0)
    losses = -sum(x for x in pnls if x <= 0)
    if losses == 0:
        return float("inf") if gains > 0 else 0.0
    return gains / losses


def _roll_day(acct, equity, today):
    if not acct.get("day"):
        acct["day"] = today
        acct["day_start_equity"] = acct.get("day_start_equity") or equity
        return
    if acct["day"] != today:
        acct["day"] = today
        acct["day_start_equity"] = equity


def risk_limits(acct, equity_now, today, daily_pct, dd_pct):
    """Returnerer en dansk begrundelse, eller None hvis kontoen må åbne nye handler.

    Ændrer ikke kontoen. Brug evaluate() når dagen skal rulles.
    """
    day_start = acct.get("day_start_equity") or 0
    if acct.get("day") == today and day_start > 0:
        day_pct = (equity_now - day_start) / day_start * 100.0
        if day_pct <= -float(daily_pct):
            return f"daglig tabsgrænse {day_pct:.2f}% <= -{daily_pct:g}%"
    peak = acct.get("peak_equity") or equity_now
    if peak > 0:
        dd = (peak - equity_now) / peak * 100.0
        if dd >= float(dd_pct):
            return f"max drawdown {dd:.2f}% >= {dd_pct:g}% fra toppen"
    return None


def evaluate(acct, equity_now, today, daily_pct, dd_pct):
    """Ruller dagen og returnerer en blokering, hvis grænsen er brudt."""
    _roll_day(acct, equity_now, today)
    if equity_now > (acct.get("peak_equity") or 0):
        acct["peak_equity"] = equity_now
    return risk_limits(acct, equity_now, today, daily_pct, dd_pct)


def refresh_accounts(st, cfg, today=None):
    """Opdaterer risk_block på alle konti. Returnerer {navn: grund|None}."""
    today = today or day_key()
    out = {}
    for name, acct in st["accounts"].items():
        eq = account_equity(acct)
        reason = evaluate(acct, eq, today, cfg.daily_loss_limit_pct, cfg.max_drawdown_pct)
        acct["risk_block"] = reason
        out[name] = reason
    return out


def prelive(trades, min_trades, min_pf, setup=None):
    """Skygge-evaluering før LIVE. trades er lukkede handler med pnl_usd og setup."""
    n = len(trades)
    if n < min_trades:
        return False, f"for få skyggehandler ({n}/{min_trades})"
    pf = profit_factor([t["pnl_usd"] for t in trades])
    if pf < min_pf:
        shown = "inf" if pf == float("inf") else f"{pf:.2f}"
        return False, f"profitfaktor {shown} < {min_pf}"
    if setup is not None:
        own = [t for t in trades if t.get("setup") == setup]
        if len(own) >= min_trades:
            spf = profit_factor([t["pnl_usd"] for t in own])
            if spf < min_pf:
                shown = "inf" if spf == float("inf") else f"{spf:.2f}"
                return False, f"setup {setup} profitfaktor {shown} < {min_pf}"
    shown = "inf" if pf == float("inf") else f"{pf:.2f}"
    return True, f"skygge godkendt (n={n}, pf={shown})"


def excursions(side, entry, max_price, min_price):
    entry = float(entry)
    if entry <= 0:
        return 0.0, 0.0
    if side == "short":
        mfe = (entry - min_price) / entry * 100.0
        mae = (entry - max_price) / entry * 100.0
    else:
        mfe = (max_price / entry - 1) * 100.0
        mae = (min_price / entry - 1) * 100.0
    return mfe, mae


def _reached_target(side, entry, max_price, min_price, tp_pct):
    if side == "short":
        return min_price <= entry * (1 - tp_pct / 100.0) * 1.001
    return max_price >= entry * (1 + tp_pct / 100.0) * 0.999


def judge(side, entry, max_price, min_price, sl_pct, tp_pct, exit_reason):
    """Vurderer om stop og mål sad rigtigt ud fra højeste og laveste pris efter indgang."""
    mfe, mae = excursions(side, entry, max_price, min_price)
    reason = (exit_reason or "").lower()
    reached = _reached_target(side, entry, max_price, min_price, tp_pct)
    if "trailing" in reason:
        if mfe >= tp_pct * 1.8:
            verdict = "mål for tæt"
        elif mfe >= tp_pct * 0.8:
            verdict = "mål velplaceret"
        else:
            verdict = "stop velplaceret"
    elif "stop" in reason:
        verdict = "stop for stramt" if reached else "stop velplaceret"
    elif "mål" in reason or "tp" in reason:
        verdict = "mål for tæt" if mfe >= tp_pct * 1.8 else "mål velplaceret"
    elif mfe < tp_pct * 0.5 and mae > -sl_pct * 0.5:
        verdict = "hverken stop eller mål blev testet"
    else:
        verdict = "exit uden for stop og mål"
    return {"mfe_pct": round(mfe, 2), "mae_pct": round(mae, 2), "verdict": verdict}


def schedule_watch(st, summary, ticks):
    st.setdefault("post_watch", []).append({
        **summary,
        "ticks_left": ticks,
    })


def advance_watch(st, markets, cfg):
    """Følger pris efter exit og skriver vurderingen når vinduet er slut."""
    done = []
    keep = []
    for item in st.get("post_watch") or []:
        market = markets.get(item["key"]) if markets else None
        if market and market.get("price"):
            item["max_price"] = max(item["max_price"], market["price"])
            item["min_price"] = min(item["min_price"], market["price"])
        item["ticks_left"] = item.get("ticks_left", 1) - 1
        if item["ticks_left"] <= 0:
            done.append(item)
        else:
            keep.append(item)
    st["post_watch"] = keep
    written = []
    for item in done:
        verdict = judge(
            item["side"], item["entry"], item["max_price"], item["min_price"],
            item["sl_pct"], item["tp_pct"], item["exit_reason"],
        )
        rec = {
            "ts": now(),
            "time": fmt_ts(),
            "strategy": item.get("strategy"),
            "coin": item.get("coin"),
            "side": item.get("side"),
            "mode": item.get("mode"),
            "entry": item.get("entry"),
            "exit_reason": item.get("exit_reason"),
            "pnl_pct": item.get("pnl_pct"),
            "paper_short": item.get("paper_short", False),
            **verdict,
        }
        _append_eval(rec)
        acct = st["accounts"].get(item.get("acct") or "")
        if acct is not None:
            acct.setdefault("evaluations", []).append(rec)
            del acct["evaluations"][:-30]
        written.append(rec)
    return written


def _append_eval(rec):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with (config.DATA_DIR / "evaluations.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
