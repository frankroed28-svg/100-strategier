"""SIGNAL pr. strategi. Lang og papir-short hvor det giver mening på spot."""
from __future__ import annotations

from . import polymarket, stratsignals


def _bs(buys, sells):
    return buys / max(sells, 1)


def signal(market, arm, cfg, ctx=None):
    """Returnerer ok, flag, side, meta. Side er long eller short."""
    if arm.market == "polymarket" or market.get("kind") == "polymarket":
        if arm.name != "polymarket":
            return False, [], "long", {}
        ok, flags, side, meta = polymarket.evaluate(market, arm)
        meta["disabled"] = not polymarket.enabled(cfg)
        if not polymarket.enabled(cfg):
            return False, flags, side, meta
        return ok, flags, side, meta
    if market.get("kind") not in (None, "dex", "spot"):
        return False, [], "long", {}
    if arm.signal in stratsignals.FNS:
        return stratsignals.evaluate(market, arm, ctx)
    kind = arm.signal
    if kind == "mid_trend":
        return _mid(market, arm)
    if kind == "dip":
        return _dip(market, arm)
    if kind == "trend":
        return _trend(market, arm)
    return False, [], "long", {}


def _mid(market, arm):
    if market["ch_h1"] >= 1 and 4 <= market["ch_h24"] <= 120 and 0.4 <= market["ch_m5"] <= 12 and market["buys_h1"] > market["sells_h1"]:
        return True, [f"optrend 1t {market['ch_h1']:+.0f}% 24t {market['ch_h24']:+.0f}%"], "long", {}
    if arm.allow_short and market["ch_h1"] <= -2 and market["ch_h24"] <= -8 and market["ch_h1"] >= -60 and -12 <= market["ch_m5"] <= -0.4 and market["sells_h1"] > market["buys_h1"]:
        return True, [
            f"nedtrend 1t {market['ch_h1']:+.0f}% 24t {market['ch_h24']:+.0f}%",
            "PAPIR-SHORT (simuleret)",
        ], "short", {}
    return False, [], "long", {}


def _dip(market, arm):
    trades = market["buys_m5"] + market["sells_m5"]
    ok = (
        market["ch_h1"] >= 1 and market["ch_h24"] >= 5
        and -12 <= market["ch_m5"] <= -1.5
        and trades >= 8 and market["buys_m5"] >= market["sells_m5"] * 0.8
    )
    if not ok:
        return False, [], "long", {}
    return True, [f"dyk 5m {market['ch_m5']:+.1f}% i optrend 24t {market['ch_h24']:+.0f}%"], "long", {}


def _trend(market, arm):
    if market["ch_h1"] > 2 and market["ch_h24"] > 8 and market["ch_h1"] < 60 and -1 <= market["ch_m5"] <= 8 and market["buys_h1"] > market["sells_h1"]:
        return True, [f"trend 1t {market['ch_h1']:+.0f}% 24t {market['ch_h24']:+.0f}%"], "long", {}
    if arm.allow_short and market["ch_h1"] < -2 and market["ch_h24"] < -8 and market["ch_h1"] > -60 and -8 <= market["ch_m5"] <= 1 and market["sells_h1"] > market["buys_h1"]:
        return True, [
            f"nedtrend 1t {market['ch_h1']:+.0f}% 24t {market['ch_h24']:+.0f}%",
            "PAPIR-SHORT (simuleret)",
        ], "short", {}
    return False, [], "long", {}
