"""VAGTEN. Kører hvert tick ved siden af REGIME og LÆRING.

Den ser på hvert signal og hver åben position. Den markerer eller blokerer
alt, der ikke har en realistisk vej til rigtige penge for en dansk privatperson
på crypto-spot (børs eller DEX):

- aktiver der ikke kan handles som spot
- markeder uden for opgaven (bolig, V3, likvidationsjagt og alt der ikke står
  på den tilladte liste)
- slukkede strategier (Polymarket mens flaget er fra)
- puljer under likviditetsgulvet (ca. 40.000 $)
- handler hvis forventede kant ikke slår gebyr plus slippage

Hver markering skrives til data/events.jsonl med strategi, symbol, grund og
handling (flag, block eller halt). Tre strategifejl inden for 24 timer standser
strategiens nye handler, indtil de nulstilles manuelt. En tynd mønt alene
standser ikke en strategi, hvis strategien selv kræver gulvet.
"""
from __future__ import annotations

from . import logger
from .sizer import slippage_pct
from .state import now

# Præcis nøgle på kind/kategori/strateginavn. Symboler røres ikke,
# så en mønt med et tilfældigt navn ikke bliver ramt.
OFF_SCOPE = {
    "housing": "boligmarked er ikke crypto-spot",
    "bolig": "boligmarked er ikke crypto-spot",
    "ignition": "ignition-strategien er ikke med",
    "liquidation": "likvidationsjagt er ikke med",
    "likvidation": "likvidationsjagt er ikke med",
    "hunter": "likvidationsjagt er ikke med",
    "v3": "V3-strategien er ikke med",
}

# Tæller med i vagt-stop. low_liq (en tynd mønt) gør ikke.
HALT_CODES = {"disabled", "not_allowed", "off_scope", "not_spot", "edge", "low_liq_strategy"}


def _book(st):
    guard = st.setdefault("guard", {"blocks": [], "halted": {}})
    guard.setdefault("blocks", [])
    guard.setdefault("halted", {})
    return guard


def _decision(action, code, reason, strategy, symbol, mode):
    return {
        "action": action,
        "code": code,
        "reason": reason,
        "strategy": strategy,
        "symbol": symbol or "—",
        "mode": "shadow" if mode == "shadow" else "live",
        "agent": "VAGTEN",
    }


def _halted_reason(st, strategy):
    return (_book(st)["halted"].get(strategy) or {}).get("reason")


def _scope_reason(market, strategy):
    fields = (
        (market.get("kind") or ""),
        (market.get("category") or ""),
        (market.get("strategy") or ""),
        strategy or "",
    )
    for raw in fields:
        if raw.lower() in OFF_SCOPE:
            return OFF_SCOPE[raw.lower()]
    return None


def _spot_reason(market, cfg):
    kind = (market.get("kind") or "dex").lower()
    if kind not in ("dex", "spot"):
        return "ikke spot på en almindelig børs eller DEX (perpetual, future og optioner er ude)"
    chain = market.get("chain")
    if chain not in set(cfg.chains):
        return f"kæden {chain} er ikke en spot-kæde botten handler"
    quote = (market.get("quote") or "").upper()
    if quote not in {q.upper() for q in cfg.quote_symbols}:
        return "parret er ikke spot mod en almindelig quote"
    if not market.get("price") or market["price"] <= 0:
        return "ingen brugbar spot-pris"
    return None


def edge_vs_cost(arm, market, size_usd, cfg):
    """Forventet kant i procent mod rundtur-gebyr plus slippage."""
    size = max(float(size_usd or 0), float(getattr(arm, "min_pos_usd", 0) or 0))
    slip = slippage_pct(size, float(market.get("liq") or 0), cfg.base_slippage_pct, cfg.slippage_jitter_pct)
    cost = 2.0 * cfg.fee_pct + slip
    if getattr(arm, "market", "dex") == "polymarket":
        price = float(market.get("price") or arm.price_max or 1)
        edge = (arm.tp_points / price * 100.0) if price else 0.0
    else:
        edge = float(arm.tp_pct)
    return edge > cost + 1e-9, edge, cost


def inspect_signal(st, cfg, strategy, arm, market, size_usd=None, mode="shadow"):
    """Vurderer et signal. size_usd=None springer kant-tjekket over (det køres efter størrelsen)."""
    symbol = market.get("symbol") or "—"
    halted = _halted_reason(st, strategy)
    if halted:
        return _decision("halt", "halted", halted, strategy, symbol, mode)

    if strategy == "polymarket" and not getattr(cfg, "polymarket_enabled", False):
        return _decision(
            "block", "disabled",
            "Polymarket er deaktiveret indtil Frank beslutter",
            strategy, symbol, mode,
        )
    allowed = set(getattr(cfg, "allowed_strategies", []) or [])
    if strategy not in allowed:
        return _decision(
            "block", "not_allowed",
            "strategien er ikke på listen over spot-strategier",
            strategy, symbol, mode,
        )
    if not getattr(arm, "enabled", True) and strategy != "polymarket":
        return _decision("block", "disabled", "strategien er slukket", strategy, symbol, mode)

    scope = _scope_reason(market, strategy)
    if scope:
        return _decision("block", "off_scope", scope, strategy, symbol, mode)

    if getattr(arm, "market", "dex") != "polymarket":
        spot = _spot_reason(market, cfg)
        if spot:
            return _decision("block", "not_spot", spot, strategy, symbol, mode)
        floor = float(cfg.guard_min_liq)
        liq = float(market.get("liq") or 0)
        if liq < floor:
            code = "low_liq_strategy" if float(getattr(arm, "min_liq", floor)) < floor else "low_liq"
            return _decision(
                "block", code,
                f"pulje ${liq:.0f} er under gulvet på ${floor:.0f}",
                strategy, symbol, mode,
            )

    if size_usd is not None:
        ok, edge, cost = edge_vs_cost(arm, market, size_usd, cfg)
        if not ok:
            return _decision(
                "block", "edge",
                f"forventet kant {edge:.1f}% slår ikke gebyr og slippage {cost:.1f}%",
                strategy, symbol, mode,
            )
    return _decision("ok", "ok", "", strategy, symbol, mode)


def _remaining_edge_pct(pos, price):
    entry = float(pos["entry_price"])
    target = float(pos.get("tp") or entry)
    if price <= 0:
        return 0.0
    if pos.get("side") == "short":
        return max(0.0, (price - target) / price * 100.0)
    return max(0.0, (target - price) / price * 100.0)


def inspect_position(st, cfg, strategy, arm, pos, market, mode="shadow"):
    """Åben position. Tynd pulje eller opbrugt kant markeres. Grove fejl blokeres."""
    symbol = pos.get("symbol") or market.get("symbol") or "—"
    market = dict(market or {})
    market.setdefault("symbol", symbol)
    scope = _scope_reason(market, strategy)
    if scope:
        return _decision("block", "off_scope", scope, strategy, symbol, mode)
    if strategy == "polymarket" and not getattr(cfg, "polymarket_enabled", False):
        return _decision(
            "block", "disabled",
            "åben Polymarket-position mens strategien er deaktiveret indtil Frank beslutter",
            strategy, symbol, mode,
        )
    if getattr(arm, "market", "dex") != "polymarket":
        liq = float(market.get("liq") or 0)
        floor = float(cfg.guard_min_liq)
        if liq < floor:
            return _decision(
                "flag", "low_liq",
                f"åben position: pulje ${liq:.0f} er under gulvet på ${floor:.0f}",
                strategy, symbol, mode,
            )
    price = float(market.get("price") or pos.get("last_price") or 0)
    left = _remaining_edge_pct(pos, price)
    slip = slippage_pct(
        float(pos.get("cost_open") or 0), float(market.get("liq") or 0),
        cfg.base_slippage_pct, cfg.slippage_jitter_pct,
    )
    exit_cost = cfg.fee_pct + slip
    if price and pos.get("tp") and left <= exit_cost:
        return _decision(
            "flag", "edge",
            f"resten af kanten {left:.1f}% dækker ikke exit-gebyr og slippage {exit_cost:.1f}%",
            strategy, symbol, mode,
        )
    return _decision("ok", "ok", "", strategy, symbol, mode)


def record(st, cfg, decision):
    """Skriver hændelsen. Block med en strategifejl tæller med til vagt-stop."""
    logger.event(
        "VAGTEN",
        decision["action"],
        decision.get("reason") or "",
        coin=decision.get("symbol") or "—",
        mode=decision.get("mode") or "shadow",
        strategy=decision.get("strategy"),
        symbol=decision.get("symbol"),
        reason=decision.get("reason") or "",
        guard_action=decision["action"],
    )
    if decision["action"] != "block" or decision.get("code") not in HALT_CODES:
        return decision
    guard = _book(st)
    ts = now()
    window = float(cfg.guard_halt_window_h) * 3600.0
    guard["blocks"] = [b for b in guard["blocks"] if ts - b["ts"] < window]
    key = [decision["strategy"], decision["symbol"], decision["code"]]
    if any(b.get("key") == key for b in guard["blocks"]):
        return decision
    guard["blocks"].append({
        "ts": ts,
        "strategy": decision["strategy"],
        "symbol": decision["symbol"],
        "code": decision["code"],
        "key": key,
        "reason": decision.get("reason") or "",
    })
    count = sum(1 for b in guard["blocks"] if b["strategy"] == decision["strategy"])
    if count >= int(cfg.guard_blocks_before_halt) and decision["strategy"] not in guard["halted"]:
        reason = (
            f"vagt-stop: {count} blokeringer på {cfg.guard_halt_window_h:g} timer. "
            "Nye handler er standset indtil manuel nulstilling."
        )
        guard["halted"][decision["strategy"]] = {"since": ts, "reason": reason, "until_reset": True}
        logger.event(
            "VAGTEN", "halt", reason,
            coin=decision.get("symbol") or "—",
            mode=decision.get("mode") or "shadow",
            strategy=decision["strategy"],
            symbol=decision.get("symbol"),
            reason=reason,
            guard_action="halt",
        )
        decision = dict(decision)
        decision["action"] = "halt"
        decision["reason"] = reason
    return decision


def reset(st, strategy=None):
    """Manuel nulstilling af vagt-stop. Uden navn nulstilles alle strategier."""
    guard = _book(st)
    if strategy:
        guard["halted"].pop(strategy, None)
        guard["blocks"] = [b for b in guard["blocks"] if b["strategy"] != strategy]
    else:
        guard["halted"] = {}
        guard["blocks"] = []
    return guard
