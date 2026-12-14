"""UDFØRELSE. Simulerede fills med gebyr, slippage, delvis gevinst, breakeven, trailing og likviditetsvagt.

DEX-shorts er kun papir og mærkes PAPIR-SHORT (simuleret). Ingen børser, ingen nøgler.
"""
from __future__ import annotations

import random

from . import learner, logger
from .equity import account_equity
from .sizer import size, slippage_pct
from .state import now

__all__ = ["size", "account_equity", "open_pos", "manage", "close"]


def _rng_uniform(rng, jitter):
    if not jitter:
        return 0.0
    return rng.uniform(0, jitter)


def _gain(pos, price):
    entry = pos["entry_price"]
    if entry <= 0:
        return 0.0
    if pos["side"] == "short":
        return (entry - price) / entry * 100.0
    return (price / entry - 1) * 100.0


def open_pos(acct, market, usd, arm, cfg, reason, feats, side="long", meta=None, rng=None):
    rng = rng or random
    meta = meta or {}
    usd = float(usd)
    if usd <= 0 or acct["cash"] < usd:
        return None
    price = float(meta.get("price") or market["price"])
    if price <= 0:
        return None
    slip = slippage_pct(usd, market["liq"], cfg.base_slippage_pct, _rng_uniform(rng, cfg.slippage_jitter_pct))
    if slip > arm.slip_cap + 1e-9:
        return None
    paper_short = side == "short"
    if paper_short:
        fill = price * (1 - slip / 100.0)
    else:
        fill = price * (1 + slip / 100.0)
    if fill <= 0:
        return None
    fee = usd * cfg.fee_pct / 100.0
    qty = (usd - fee) / fill
    if arm.market == "polymarket":
        sl_pct = arm.sl_points / fill * 100.0
        tp_pct = arm.tp_points / fill * 100.0
        sl = fill - arm.sl_points
        tp = fill + arm.tp_points
    elif paper_short:
        sl_pct = arm.sl_pct
        tp_pct = arm.tp_pct
        sl = fill * (1 + arm.sl_pct / 100.0)
        tp = fill * (1 - arm.tp_pct / 100.0)
    else:
        sl_pct = arm.sl_pct
        tp_pct = arm.tp_pct
        sl = fill * (1 - arm.sl_pct / 100.0)
        tp = fill * (1 + arm.tp_pct / 100.0)
    label = "PAPIR-SHORT (simuleret)" if paper_short else "papirkøb"
    if meta.get("outcome"):
        label = f"papirkøb {meta['outcome']}"
    full_reason = f"{label} [{arm.label}] {reason}"
    pid = acct["next_id"]
    acct["next_id"] += 1
    acct["cash"] -= usd
    acct["fees_paid"] += fee
    acct["slip_cost"] += usd * slip / 100.0
    pos = {
        "id": pid,
        "key": f"{market['chain']}:{market['token']}",
        "chain": market["chain"],
        "token": market["token"],
        "symbol": market["symbol"],
        "url": market.get("url"),
        "dex": market.get("dex"),
        "opened": now(),
        "arm": arm.name,
        "side": "short" if paper_short else "long",
        "paper_short": paper_short,
        "outcome": meta.get("outcome"),
        "entry_price": fill,
        "signal_price": price,
        "qty": qty,
        "cost": usd,
        "cost_open": usd,
        "entry_fee": fee,
        "proceeds": 0.0,
        "entry_liq": market["liq"],
        "prev_liq": market["liq"],
        "sl": sl,
        "tp": tp,
        "sl_pct": sl_pct,
        "tp_pct": tp_pct,
        "tp1_done": False,
        "trailing": False,
        "last_price": price,
        "max_price": price,
        "min_price": price,
        "missing": 0,
        "entry_reason": full_reason,
        "features": feats,
        "partials": [],
        "entry_slip": slip,
        "setup": f"{arm.name}|{side}|{arm.signal}",
    }
    acct["positions"].append(pos)
    mode = "live" if acct["name"] == "live" else "shadow"
    logger.trade(
        "open", full_reason, id=pid, symbol=market["symbol"], chain=market["chain"], token=market["token"],
        arm=arm.name, side=pos["side"], paper_short=paper_short, size_usd=usd, entry_price=fill,
        slippage_pct=slip, fee_usd=fee, liq=market["liq"], mode=mode, setup=pos["setup"],
    )
    return pos


def _apply_long(acct, pos, frac, price, liq, cfg, rng):
    qty = pos["qty"] * frac
    gross_mid = qty * price
    slip = min(slippage_pct(gross_mid, liq, cfg.base_slippage_pct, _rng_uniform(rng, cfg.slippage_jitter_pct)), 99.0)
    gross = gross_mid * (1 - slip / 100.0)
    fee = gross * cfg.fee_pct / 100.0
    net = gross - fee
    cost_part = pos["cost_open"] * frac
    pos["qty"] -= qty
    pos["cost_open"] -= cost_part
    pos["entry_fee"] = pos.get("entry_fee", 0) * (1 - frac)
    pos["proceeds"] += net
    acct["cash"] += net
    acct["fees_paid"] += fee
    acct["slip_cost"] += gross_mid - gross
    return net, slip, fee


def _apply_short(acct, pos, frac, price, liq, cfg, rng):
    qty = pos["qty"] * frac
    cover_mid = qty * price
    slip = min(slippage_pct(cover_mid, liq, cfg.base_slippage_pct, _rng_uniform(rng, cfg.slippage_jitter_pct)), 99.0)
    cover_fill = price * (1 + slip / 100.0)
    cover = qty * cover_fill
    fee_x = cover * cfg.fee_pct / 100.0
    margin = pos["cost_open"] * frac
    fee_e = pos.get("entry_fee", 0) * frac
    cash_back = margin - fee_e + qty * (pos["entry_price"] - cover_fill) - fee_x
    pos["qty"] -= qty
    pos["cost_open"] -= margin
    pos["entry_fee"] = pos.get("entry_fee", 0) - fee_e
    pos["proceeds"] += cash_back
    acct["cash"] += cash_back
    acct["fees_paid"] += fee_x
    acct["slip_cost"] += abs(cover - cover_mid)
    return cash_back, slip, fee_x


def partial(acct, pos, frac, market, cfg, reason, rng=None):
    rng = rng or random
    price = market["price"]
    liq = market["liq"]
    if pos["side"] == "short":
        net, slip, fee = _apply_short(acct, pos, frac, price, liq, cfg, rng)
    else:
        net, slip, fee = _apply_long(acct, pos, frac, price, liq, cfg, rng)
    pos["partials"].append({"ts": now(), "frac": frac, "net": round(net, 4), "reason": reason})
    mode = "live" if acct["name"] == "live" else "shadow"
    logger.trade("partial", reason, id=pos["id"], symbol=pos["symbol"], frac=frac, net=net,
                 slippage_pct=slip, fee_usd=fee, mode=mode, arm=pos["arm"], paper_short=pos["paper_short"])
    return net


def close(acct, pos, market, cfg, reason, cooldown_min, rng=None, regime_exit=None):
    rng = rng or random
    if market is None:
        # Ingen pris: antag værdiløs for lang, og dårligt dække for short.
        if pos["side"] == "short":
            market = {"price": pos["last_price"] * 1.5 if pos["last_price"] else pos["entry_price"], "liq": pos.get("prev_liq") or 1}
        else:
            market = {"price": 0.0, "liq": pos.get("prev_liq") or 1}
            acct["cash"] += 0
            # Fall through with price 0: long sell yields ~0.
    price = market["price"]
    liq = market.get("liq") or 0
    if pos["side"] == "short":
        net, slip, fee = _apply_short(acct, pos, 1.0, max(price, 1e-12), max(liq, 1), cfg, rng)
        exit_px = price * (1 + slip / 100.0)
    else:
        if price <= 0:
            pos["proceeds"] += 0
            pos["qty"] = 0
            pos["cost_open"] = 0
            net, slip, fee = 0.0, 100.0, 0.0
            exit_px = 0.0
        else:
            net, slip, fee = _apply_long(acct, pos, 1.0, price, max(liq, 1), cfg, rng)
            exit_px = price * (1 - slip / 100.0)
    pnl = pos["proceeds"] - pos["cost"]
    pct = pnl / pos["cost"] * 100.0 if pos["cost"] else 0.0
    acct["realized_pnl"] += pnl
    acct["trades_closed"] += 1
    acct["wins" if pnl > 0 else "losses"] += 1
    acct["results"].append(round(pct, 2))
    del acct["results"][:-200]
    acct["positions"] = [p for p in acct["positions"] if p["id"] != pos["id"]]
    acct["cooldowns"][pos["key"]] = now() + cooldown_min * 60
    mode = "live" if acct["name"] == "live" else "shadow"
    rec = {
        "ts": now(),
        "pnl_usd": round(pnl, 4),
        "pnl_pct": round(pct, 2),
        "setup": pos.get("setup"),
        "strategy": pos["arm"],
        "side": pos["side"],
        "code_path": "papir-short" if pos["paper_short"] else ("polymarket" if pos.get("outcome") else "lang"),
        "symbol": pos["symbol"],
        "exit_reason": reason,
        "mfe_pct": None,
        "mae_pct": None,
        "tp_pct": pos["tp_pct"],
        "sl_pct": pos["sl_pct"],
    }
    from .riskguard import excursions
    mfe, mae = excursions(pos["side"], pos["entry_price"], pos["max_price"], pos["min_price"])
    rec["mfe_pct"] = round(mfe, 2)
    rec["mae_pct"] = round(mae, 2)
    acct.setdefault("closed", []).append(rec)
    del acct["closed"][:-400]
    logger.trade(
        "close", reason, id=pos["id"], symbol=pos["symbol"], chain=pos["chain"], token=pos["token"],
        arm=pos["arm"], side=pos["side"], paper_short=pos["paper_short"], size_usd=pos["cost"],
        entry_price=pos["entry_price"], exit_price=exit_px, proceeds=pos["proceeds"], pnl_usd=pnl,
        pnl_pct=pct, slippage_pct=slip, fee_usd=fee, held_min=(now() - pos["opened"]) / 60,
        max_price=pos["max_price"], min_price=pos["min_price"], mfe_pct=rec["mfe_pct"],
        mae_pct=rec["mae_pct"], mode=mode, setup=pos.get("setup"),
    )
    learner.record(acct["name"], pos, pct, reason)
    from .analyst import record_trade
    record_trade({
        "strategy": pos["arm"],
        "symbol": pos["symbol"],
        "side": pos["side"],
        "entry": pos["entry_price"],
        "exit": exit_px,
        "pnl_usd": pnl,
        "pnl_pct": pct,
        "hold_min": (now() - pos["opened"]) / 60.0,
        "mfe_pct": rec["mfe_pct"],
        "mae_pct": rec["mae_pct"],
        "sl_pct": pos.get("sl_pct"),
        "tp_pct": pos.get("tp_pct"),
        "partials": len(pos.get("partials") or []),
        "regime_entry": (pos.get("features") or {}).get("regime"),
        "regime_exit": regime_exit,
        "exit_reason": reason,
        "mode": mode,
        "paper_short": bool(pos.get("paper_short")),
    })
    summary = {
        "acct": acct["name"],
        "key": pos["key"],
        "side": pos["side"],
        "entry": pos["entry_price"],
        "max_price": pos["max_price"],
        "min_price": pos["min_price"],
        "sl_pct": pos["sl_pct"],
        "tp_pct": pos["tp_pct"],
        "exit_reason": reason,
        "pnl_pct": pct,
        "coin": pos["symbol"],
        "strategy": pos["arm"],
        "mode": mode,
        "paper_short": pos["paper_short"],
    }
    return pnl, pct, summary


def manage(acct, pos, market, arm, cfg, rng=None):
    """Returnerer en slut-grund, eller None. Delvise salg klares her."""
    rng = rng or random
    if market is None or not market.get("price"):
        pos["missing"] = pos.get("missing", 0) + 1
        if pos["missing"] >= cfg.missing_exit_ticks:
            return f"kurs mangler {pos['missing']} ticks"
        return None
    pos["missing"] = 0
    price = market["price"]
    pos["last_price"] = price
    pos["max_price"] = max(pos["max_price"], price)
    pos["min_price"] = min(pos["min_price"], price)
    gain = _gain(pos, price)
    entry = pos["entry_price"]
    if pos["side"] == "short":
        peak = (entry - pos["min_price"]) / entry * 100.0 if entry else 0.0
    else:
        peak = (pos["max_price"] / entry - 1) * 100.0 if entry else 0.0
    held = (now() - pos["opened"]) / 60.0
    liq = market.get("liq") or 0
    prev = pos.get("prev_liq") or liq
    pos["prev_liq"] = liq
    if prev > 0 and liq < prev * (1 - arm.liq_tick_drop_pct / 100.0):
        return f"LIKVIDITETSVAGT: pulje faldt {liq / prev * 100 - 100:.0f}% på én tick"
    if pos["entry_liq"] > 0 and liq < pos["entry_liq"] * (1 - arm.liq_drain_pct / 100.0):
        return f"LIKVIDITETSVAGT: pulje {liq / pos['entry_liq'] * 100 - 100:.0f}% siden indgang"
    hit_sl = price >= pos["sl"] if pos["side"] == "short" else price <= pos["sl"]
    if hit_sl:
        if pos["trailing"]:
            return f"trailing-stop {arm.trail_pct:g}% fra bedste pris (top {peak:+.0f}%)"
        if pos["tp1_done"]:
            return "breakeven-stop efter delvis gevinst"
        return f"stop-loss -{arm.sl_pct:g}% (fyldt {gain:+.0f}%)"
    hit_tp = price <= pos["tp"] if pos["side"] == "short" else price >= pos["tp"]
    if hit_tp and not pos["tp1_done"]:
        if arm.tp1_frac >= 0.999:
            return f"mål +{arm.tp_pct:g}%"
        partial(acct, pos, arm.tp1_frac, market, cfg, f"mål +{arm.tp_pct:g}%: sælger {arm.tp1_frac * 100:.0f}%", rng)
        pos["tp1_done"] = True
        if arm.be_after_tp1:
            if pos["side"] == "short":
                pos["sl"] = min(pos["sl"], entry * 0.988)
            else:
                pos["sl"] = max(pos["sl"], entry * 1.012)
    if peak >= arm.trail_act_pct:
        if pos["side"] == "short":
            trail = pos["min_price"] * (1 + arm.trail_pct / 100.0)
            if trail < pos["sl"]:
                pos["sl"] = trail
                pos["trailing"] = True
        else:
            trail = pos["max_price"] * (1 - arm.trail_pct / 100.0)
            if trail > pos["sl"]:
                pos["sl"] = trail
                pos["trailing"] = True
    if not pos["tp1_done"] and held >= arm.stale_min and peak < arm.stale_gain_pct:
        return f"theta-exit: ikke +{arm.stale_gain_pct:g}% inden {arm.stale_min:g} min (top {peak:+.1f}%)"
    if held >= arm.time_stop_min:
        return f"tids-stop {arm.time_stop_min:g} min"
    return None
