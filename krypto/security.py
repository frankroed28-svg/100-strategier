"""RUGTJEK. Holdere, insidere, dev, mint/freeze, låst LP, drænet likviditet. Fail-closed."""
from __future__ import annotations

from .state import now

POOLISH = {"AMM", "LOCKER", "BURN", "DEX", "PROGRAM", "BRIDGE", "CEX", "PLATFORM"}
DEAD = {
    "0x000000000000000000000000000000000000dead",
    "0x0000000000000000000000000000000000000000",
}


def _f(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def sol_facts(report):
    known = report.get("knownAccounts") or {}
    pool_owners = set()
    for addr, meta in known.items():
        if (meta.get("type") or "").upper() in POOLISH:
            pool_owners.add(addr)
    for mk in report.get("markets") or []:
        for side in ("liquidityAAccount", "liquidityBAccount"):
            acc = mk.get(side) or {}
            if acc.get("owner"):
                pool_owners.add(acc["owner"])
        if mk.get("pubkey"):
            pool_owners.add(mk["pubkey"])
    holders = report.get("topHolders") or []
    real = [h for h in holders if h.get("owner") not in pool_owners and h.get("address") not in pool_owners]
    top10 = sum(_f(h.get("pct"), 0) or 0 for h in real[:10])
    insiders_top = sum(1 for h in real[:20] if h.get("insider"))
    supply = _f((report.get("token") or {}).get("supply"), 0) or 0
    creator_bal = _f(report.get("creatorBalance"), 0) or 0
    creator_pct = (creator_bal / supply * 100) if supply > 0 else 0.0
    locked = []
    for mk in report.get("markets") or []:
        lp = mk.get("lp") or {}
        val = _f(lp.get("lpLockedPct"))
        if val is not None:
            locked.append(val)
    lp_locked = max(locked) if locked else None
    danger = [x.get("name") for x in report.get("risks") or [] if x.get("level") == "danger"]
    fee = report.get("transferFee") or {}
    return {
        "src": "rugcheck",
        "top10": round(top10, 2),
        "insiders": int(report.get("graphInsidersDetected") or 0) + insiders_top,
        "creator_pct": round(creator_pct, 2),
        "holders": int(report.get("totalHolders") or 0),
        "lp_locked": lp_locked,
        "mint_auth": bool(report.get("mintAuthority")),
        "freeze_auth": bool(report.get("freezeAuthority")),
        "rugged": bool(report.get("rugged")),
        "danger": danger,
        "score": report.get("score_normalised"),
        "tax": _f(fee.get("pct"), 0) or 0.0,
    }


def evm_facts(raw):
    holders = raw.get("holders") or []
    real = [
        h for h in holders
        if str(h.get("is_contract")) != "1" and str(h.get("is_locked")) != "1"
        and (h.get("address") or "").lower() not in DEAD
    ]
    top10 = sum((_f(h.get("percent"), 0) or 0) * 100 for h in real[:10])
    lp_holders = raw.get("lp_holders") or []
    lp_locked = sum(
        (_f(h.get("percent"), 0) or 0) * 100 for h in lp_holders
        if str(h.get("is_locked")) == "1" or (h.get("address") or "").lower() in DEAD
    )
    danger = []
    for key, label in (
        ("is_honeypot", "honeypot"),
        ("cannot_sell_all", "kan ikke sælge alt"),
        ("hidden_owner", "skjult ejer"),
        ("owner_change_balance", "ejer kan ændre saldi"),
        ("transfer_pausable", "overførsel kan pauses"),
        ("is_blacklisted", "blacklist"),
    ):
        if str(raw.get(key)) == "1":
            danger.append(label)
    return {
        "src": "goplus",
        "top10": round(top10, 2),
        "insiders": 0,
        "creator_pct": round((_f(raw.get("creator_percent"), 0) or 0) * 100, 2),
        "holders": int(_f(raw.get("holder_count"), 0) or 0),
        "lp_locked": round(lp_locked, 1),
        "mint_auth": str(raw.get("is_mintable")) == "1",
        "freeze_auth": False,
        "rugged": False,
        "danger": danger,
        "score": None,
        "tax": max(_f(raw.get("buy_tax"), 0) or 0, _f(raw.get("sell_tax"), 0) or 0) * 100,
    }


def facts(market, st, cfg, client):
    if market.get("kind") == "polymarket":
        return {"src": "polymarket", "top10": 0, "insiders": 0, "creator_pct": 0, "holders": 0,
                "lp_locked": None, "mint_auth": False, "freeze_auth": False, "rugged": False,
                "danger": [], "score": None, "tax": 0}, None, False
    key = f"{market['chain']}:{market['token']}"
    cached = st.setdefault("seccache", {}).get(key)
    if cached and now() - cached["ts"] < cfg.sec_cache_min * 60:
        return cached.get("facts"), cached.get("err"), False
    try:
        parsed = client.facts(market, cfg)
        st["seccache"][key] = {"ts": now(), "facts": parsed}
        return parsed, None, True
    except Exception as exc:  # noqa: BLE001
        err = f"sikkerhedsdata fejlede ({str(exc)[:80]})"
        st["seccache"][key] = {"ts": now() - cfg.sec_cache_min * 60 + 300, "err": err}
        return None, err, True


def market_rules(market, arm, liqhist):
    if market.get("kind") == "polymarket":
        fails = []
        if market.get("closed"):
            fails.append("markedet er lukket")
        if market.get("liq", 0) < arm.min_liq:
            fails.append(f"likviditet ${market.get('liq', 0):.0f} < ${arm.min_liq:.0f}")
        return fails
    fails = []
    liq = market["liq"]
    if liq < arm.min_liq:
        fails.append(f"likviditet ${liq / 1000:.0f}k < ${arm.min_liq / 1000:.0f}k")
    elif liq > arm.max_liq:
        fails.append(f"likviditet ${liq / 1000:.0f}k > ${arm.max_liq / 1000:.0f}k")
    age = market.get("age_min")
    if age is None:
        fails.append("alder ukendt")
    elif age < arm.min_age_min:
        fails.append(f"for ny ({age:.0f}m)")
    elif age > arm.max_age_h * 60:
        fails.append(f"for gammel ({age / 60:.0f}t)")
    if liq > 0:
        vol_ratio = market["vol_h24"] / liq
        if not (arm.vol24_liq_min <= vol_ratio <= arm.vol24_liq_max):
            fails.append(f"vol24/liq {vol_ratio:.1f}")
        if market["fdv"] > 0 and market["fdv"] / liq > arm.max_fdv_liq:
            fails.append(f"FDV/liq {market['fdv'] / liq:.0f}")
    if not (arm.min_fdv <= market["fdv"] <= arm.max_fdv):
        fails.append(f"FDV ${market['fdv'] / 1000:.0f}k")
    trades = market["buys_h1"] + market["sells_h1"]
    if trades < arm.h1_txns_min:
        fails.append(f"h1 handler {trades}")
    if market["sells_h1"] < arm.h1_sells_min:
        fails.append(f"h1 salg {market['sells_h1']}")
    if liqhist:
        peak = max(row[1] for row in liqhist[-10:])
        if peak > 0 and liq / peak < arm.liq_trend_min:
            fails.append(f"likviditet drænes ({liq / peak * 100 - 100:.0f}% fra top)")
    return fails


def security_rules(facts_row, arm):
    if facts_row is None:
        return ["ingen sikkerhedsdata (fail-closed)"], []
    if arm.market == "polymarket":
        return [], ["offentligt polymarket-marked"]
    fails, notes = [], []
    if facts_row["rugged"]:
        fails.append("markeret RUGGED")
    if facts_row["danger"]:
        fails.append("fare: " + "; ".join(facts_row["danger"][:3]))
    if facts_row["top10"] > arm.top10_max:
        fails.append(f"top10 ejer {facts_row['top10']:.0f}% > {arm.top10_max:.0f}%")
    if facts_row["insiders"] > arm.insiders_max:
        fails.append(f"insider-netværk {facts_row['insiders']}")
    if facts_row["creator_pct"] > arm.creator_pct_max:
        fails.append(f"dev ejer {facts_row['creator_pct']:.1f}%")
    if facts_row["holders"] and facts_row["holders"] < arm.holders_min:
        fails.append(f"kun {facts_row['holders']} holdere")
    if arm.require_no_authority and (facts_row["mint_auth"] or facts_row["freeze_auth"]):
        fails.append("mint/freeze-authority aktiv")
    if facts_row["tax"] > arm.evm_tax_max:
        fails.append(f"skat {facts_row['tax']:.0f}%")
    if facts_row["score"] is not None and facts_row["score"] > arm.sol_score_max:
        fails.append(f"rugcheck-score {facts_row['score']}")
    lp = facts_row["lp_locked"]
    if arm.lp_locked_min > 0 and (lp is None or lp < arm.lp_locked_min):
        fails.append(f"LP låst {lp if lp is not None else '?'}%")
    notes.append(f"top10 {facts_row['top10']:.0f}%")
    notes.append(f"{facts_row['holders']} holdere")
    if lp is not None:
        notes.append(f"LP låst {lp:.0f}%")
    return fails, notes
