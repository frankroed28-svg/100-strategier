"""Polymarket-modul. Deaktiveret indtil Frank beslutter.

Flaget polymarket_enabled er false som standard, og allokeringen er 0.
Modulet kan hente offentlige markeder og beskrive et papirkøb af ja/nej,
men vagten blokerer det så længe flaget er slukket. Ingen rigtige ordrer.
"""
from __future__ import annotations

import json


def enabled(cfg):
    return bool(getattr(cfg, "polymarket_enabled", False))


def fetch_markets(cfg, getter):
    """getter(url, timeout) -> JSON. Kaldes ikke når modulet er slukket."""
    if not enabled(cfg):
        return []
    url = (
        "https://gamma-api.polymarket.com/markets"
        "?active=true&closed=false&limit=25&order=volume24hr&ascending=false"
    )
    data = getter(url, cfg.http_timeout)
    if isinstance(data, dict):
        data = data.get("markets") or data.get("data") or []
    return [_normalize(row) for row in data if isinstance(row, dict)]


def _as_list(value):
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def _normalize(row):
    prices = _as_list(row.get("outcomePrices"))
    yes = float(prices[0]) if prices else 0.0
    no = float(prices[1]) if len(prices) > 1 else max(0.0, 1.0 - yes)
    change = row.get("oneDayPriceChange")
    try:
        yes_change = float(change) if change is not None else 0.0
    except (TypeError, ValueError):
        yes_change = 0.0
    question = row.get("question") or row.get("slug") or "Polymarket"
    return {
        "kind": "polymarket",
        "chain": "polymarket",
        "token": str(row.get("conditionId") or row.get("id") or question),
        "symbol": " ".join(str(question).split()[:6])[:42],
        "question": question,
        "price": yes,
        "yes_price": yes,
        "no_price": no,
        "yes_change": yes_change,
        "no_change": -yes_change,
        "liq": float(row.get("liquidityNum") or row.get("liquidity") or 0),
        "vol_h24": float(row.get("volume24hr") or row.get("volumeNum") or 0),
        "closed": bool(row.get("closed")),
        "quote": "USDC",
        "dex": "polymarket",
        "url": "https://polymarket.com/event/" + str(row.get("slug") or ""),
    }


def evaluate(market, arm):
    """Returnerer (ok, flag, side, meta). Side er altid lang (køb af ja eller nej)."""
    if market.get("closed"):
        return False, [], "long", {}
    for outcome, price_key, change_key, label in (
        ("ja", "yes_price", "yes_change", "ja"),
        ("nej", "no_price", "no_change", "nej"),
    ):
        price = float(market.get(price_key) or 0)
        change = float(market.get(change_key) or 0)
        if not (arm.price_min <= price <= arm.price_max and change >= arm.pm_min_change):
            continue
        if price + arm.tp_points > 0.97 or price - arm.sl_points < 0.02:
            continue
        flags = [f"papir {label} {price:.2f} ændring {change:+.2f}"]
        return True, flags, "long", {"outcome": outcome, "price": price}
    return False, [], "long", {}
