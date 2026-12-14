"""SKANNER. Finder puljer og priser. Handler ikke."""
from __future__ import annotations

from .state import now


def _f(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def pick_pair(pairs, token_addr, quote_syms):
    best = None
    for pair in pairs:
        base = (pair.get("baseToken") or {}).get("address", "")
        if base.lower() != token_addr.lower():
            continue
        quote = (pair.get("quoteToken") or {}).get("symbol", "").upper()
        if quote not in quote_syms:
            continue
        liq = _f((pair.get("liquidity") or {}).get("usd"))
        if best is None or liq > _f((best.get("liquidity") or {}).get("usd")):
            best = pair
    return best


def add_vol_ratio(market):
    rest = max(market["vol_h1"] - market["vol_m5"], 0.0)
    avg5 = rest / 11.0
    market["vol_ratio"] = (market["vol_m5"] / avg5) if avg5 >= 50 else None
    return market


def summarize(pair, _pairs_all=None):
    """Flad DexScreener-pulje. Uden de døde felter spread_pct og has_social."""
    tx = pair.get("txns") or {}
    m5, h1, h24 = tx.get("m5") or {}, tx.get("h1") or {}, tx.get("h24") or {}
    vol = pair.get("volume") or {}
    pc = pair.get("priceChange") or {}
    created = pair.get("pairCreatedAt")
    market = {
        "kind": "dex",
        "chain": pair.get("chainId"),
        "dex": pair.get("dexId"),
        "pair": pair.get("pairAddress"),
        "url": pair.get("url"),
        "token": pair["baseToken"]["address"],
        "symbol": pair["baseToken"].get("symbol", "?"),
        "quote": (pair.get("quoteToken") or {}).get("symbol"),
        "price": _f(pair.get("priceUsd")),
        "liq": _f((pair.get("liquidity") or {}).get("usd")),
        "fdv": _f(pair.get("fdv")),
        "mcap": _f(pair.get("marketCap")),
        "vol_m5": _f(vol.get("m5")),
        "vol_h1": _f(vol.get("h1")),
        "vol_h24": _f(vol.get("h24")),
        "buys_m5": int(_f(m5.get("buys"))),
        "sells_m5": int(_f(m5.get("sells"))),
        "buys_h1": int(_f(h1.get("buys"))),
        "sells_h1": int(_f(h1.get("sells"))),
        "buys_h24": int(_f(h24.get("buys"))),
        "sells_h24": int(_f(h24.get("sells"))),
        "ch_m5": _f(pc.get("m5")),
        "ch_h1": _f(pc.get("h1")),
        "ch_h24": _f(pc.get("h24")),
        "age_min": (now() - created / 1000) / 60 if created else None,
    }
    return add_vol_ratio(market)


def _live(st, cfg, client, extra_tokens):
    stats = {"discovered": 0, "new": 0, "errors": []}
    wl = st["watchlist"]
    ts = now()
    disc, combos, errors, _cursor = client.discover(cfg)
    stats["errors"].extend(errors)
    cur = st.get("gecko_cursor", 0) % max(len(combos), 1)
    sel = [combos[(cur + i) % len(combos)] for i in range(min(cfg.gecko_calls_per_tick, len(combos)))]
    st["gecko_cursor"] = cur + len(sel)
    gd, gerr = client.gecko(sel, cfg)
    stats["errors"].extend(gerr)
    for key, row in gd.items():
        if key in disc:
            disc[key]["src"] |= row["src"]
        else:
            disc[key] = row
    for key, row in disc.items():
        if row["chain"] not in cfg.chains:
            continue
        stats["discovered"] += 1
        existing = wl.get(key)
        if existing is None:
            wl[key] = {
                "chain": row["chain"], "address": row["address"], "first_seen": ts, "last_seen": ts,
                "src": sorted(row["src"]), "new": True,
            }
            stats["new"] += 1
        else:
            existing["last_seen"] = ts
            existing["src"] = sorted(set(existing.get("src", [])) | row["src"])
    for key in list(wl):
        if ts - wl[key]["last_seen"] > cfg.watchlist_ttl_h * 3600:
            del wl[key]
    if len(wl) > cfg.watchlist_max:
        for key in sorted(wl, key=lambda k: wl[k]["last_seen"])[: len(wl) - cfg.watchlist_max]:
            del wl[key]
    want = {k: (v["chain"], v["address"]) for k, v in wl.items()}
    for key, chain, addr in extra_tokens:
        want[key] = (chain, addr)
    by_chain = {}
    for key, (chain, addr) in want.items():
        by_chain.setdefault(chain, []).append(addr)
    quotes = {s.upper() for s in cfg.quote_symbols}
    markets = {}
    for chain, addrs in by_chain.items():
        try:
            pairs = client.quotes(chain, addrs, cfg)
        except Exception as exc:  # noqa: BLE001
            stats["errors"].append(f"dex_tokens {chain}: {exc}")
            continue
        for addr in addrs:
            pair = pick_pair(pairs, addr, quotes)
            if pair is None:
                continue
            market = summarize(pair)
            key = f"{chain}:{addr}"
            market["src"] = wl.get(key, {}).get("src", [])
            market["is_new"] = wl.get(key, {}).get("new", False)
            market["key"] = key
            markets[key] = market
    held = set(st.get("_pos_keys") or [])
    for key, market in list(markets.items()):
        if key in wl:
            wl[key]["symbol"] = market["symbol"]
            wl[key]["new"] = False
            if market["liq"] < cfg.watchlist_min_liq and key not in held:
                del wl[key]
                if key not in held:
                    markets.pop(key, None)
    if getattr(cfg, "polymarket_enabled", False):
        try:
            for market in client.polymarket(cfg):
                market["key"] = f"polymarket:{market['token']}"
                market.setdefault("vol_m5", 0)
                market.setdefault("vol_h1", 0)
                market.setdefault("ch_m5", 0)
                market.setdefault("ch_h1", 0)
                market.setdefault("ch_h24", 0)
                market.setdefault("age_min", None)
                market.setdefault("fdv", 0)
                market.setdefault("buys_m5", 0)
                market.setdefault("sells_m5", 0)
                market.setdefault("buys_h1", 0)
                market.setdefault("sells_h1", 0)
                market.setdefault("is_new", False)
                market.setdefault("src", ["polymarket"])
                markets[market["key"]] = market
        except Exception as exc:  # noqa: BLE001
            stats["errors"].append(f"polymarket: {exc}")
    stats["markets"] = len(markets)
    return markets, stats


def refresh(st, cfg, client, extra_tokens=()):
    if getattr(client, "ready_markets", None):
        markets = client.ready_markets()
        return markets, {"discovered": len(markets), "new": len(markets), "errors": [], "markets": len(markets)}
    return _live(st, cfg, client, extra_tokens)
