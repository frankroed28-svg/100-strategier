"""STØRRELSE. Risiko-baseret papirstørrelse, loft på puljens likviditet og slippage.

Bruges af udførelsen. Den gamle v1-sizer, som kun den døde executor importerede, er ikke med.
"""
from __future__ import annotations

from .equity import account_equity


def slippage_pct(size_usd, liq, base_pct, jitter_pct=0.0):
    if liq <= 0:
        return 100.0
    return base_pct + size_usd / (liq / 2.0) * 100.0 + jitter_pct


def size(acct, market, arm, cfg, mult=1.0):
    """Returnerer (usd, note). usd == 0 betyder at handlen afvises."""
    if len(acct["positions"]) >= arm.max_open:
        return 0.0, f"max {arm.max_open} åbne"
    eq = account_equity(acct)
    mult = max(0.0, float(mult))
    open_exp = sum(p["cost_open"] for p in acct["positions"])
    stop = arm.assumed_stop_loss_pct or arm.sl_pct
    risk_usd = eq * arm.risk_pct / stop * mult if stop else 0.0
    caps = {
        "risiko": risk_usd,
        "max-position": eq * arm.max_pos_pct / 100.0,
        "eksponering": eq * arm.max_total_pct / 100.0 - open_exp,
        "pulje-likviditet": market["liq"] * arm.max_pos_liq_pct / 100.0,
        "kontant": acct["cash"],
    }
    bind = min(caps, key=caps.get)
    raw = caps[bind]
    if raw < arm.min_pos_usd:
        return 0.0, f"størrelse ${raw:.0f} < ${arm.min_pos_usd:.0f} ({bind})"
    est = slippage_pct(raw, market["liq"], cfg.base_slippage_pct, cfg.slippage_jitter_pct)
    if est > arm.slip_cap:
        room = (arm.slip_cap - cfg.base_slippage_pct - cfg.slippage_jitter_pct) / 100.0 * (market["liq"] / 2.0)
        if room < arm.min_pos_usd:
            return 0.0, f"slippage {est:.1f}% > {arm.slip_cap}%"
        raw, bind = room, "slippage-loft"
    usd = round(raw, 2)
    share = usd / eq * 100 if eq else 0
    return usd, (
        f"{share:.1f}% af egenkapital (loft: {bind}; tab ved stop ca. {usd * stop / eq:.1f}% "
        f"af egenkapitalen, multiplikator {mult:.2f}x)"
    )
