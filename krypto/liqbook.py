"""Likviditetshistorik fra de puljer skanneren allerede har. Ingen ekstra kald."""
from __future__ import annotations

import json

from . import config

KEEP_S = 24 * 3600
TARGET_S = 6 * 3600
LOW_S = int(5.5 * 3600)
HIGH_S = int(6.5 * 3600)


def _path():
    return config.DATA_DIR / "liq_history.json"


def load():
    path = _path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def save(history):
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    _path().write_text(json.dumps(history, ensure_ascii=False), encoding="utf-8")


def prune(history, now):
    cutoff = now - KEEP_S
    out = {}
    for key, rows in history.items():
        kept = [row for row in rows if len(row) >= 3 and row[0] >= cutoff]
        if kept:
            out[key] = kept
    return out


def record(history, key, ts, liq, price):
    rows = list(history.get(key) or [])
    rows.append([round(ts, 3), float(liq), float(price)])
    history[key] = rows
    return history


def record_markets(markets, now):
    """Gemmer likviditet og pris for hver scannet DEX-pulje og smider alt ældre end 24 timer."""
    history = prune(load(), now)
    for key, market in markets.items():
        if market.get("kind") not in (None, "dex", "spot"):
            continue
        liq = market.get("reserve_in_usd")
        if liq is None:
            liq = market.get("liq")
        price = market.get("price")
        if not key or liq is None or not price:
            continue
        record(history, key, now, liq, price)
    history = prune(history, now)
    save(history)
    return history


def reference(history, key, now):
    """Nærmeste prøve 5,5–6,5 timer tilbage. None hvis der ikke er nogen."""
    best = None
    best_dist = None
    for row in history.get(key) or []:
        if len(row) < 3:
            continue
        age = now - row[0]
        if LOW_S <= age <= HIGH_S:
            dist = abs(age - TARGET_S)
            if best is None or dist < best_dist:
                best = row
                best_dist = dist
    return best


def entry_ok(market, history, now):
    """Lang kun: likviditet op mindst 30 % på ~6 timer, pris inden for ±3 %."""
    liq = market.get("reserve_in_usd")
    if liq is None:
        liq = market.get("liq") or 0
    price = market.get("price") or 0
    if liq < 40000 or price <= 0:
        return False, ""
    key = market.get("key")
    ref = reference(history or {}, key, now)
    if not ref:
        return False, ""
    _, old_liq, old_price = ref
    if old_liq <= 0 or old_price <= 0:
        return False, ""
    liq_chg = liq / old_liq - 1
    price_chg = price / old_price - 1
    if liq_chg >= 0.30 and abs(price_chg) <= 0.03:
        return True, f"likviditet {liq_chg * 100:.0f}% pris {price_chg * 100:+.1f}% på 6t"
    return False, ""
