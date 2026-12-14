"""GeckoTerminal-lys og få handler. Fælles cache, højst 25 kald i minuttet."""
from __future__ import annotations

import time

from . import data, logger

LIMIT = 25
WINDOW = 60
OHLCV_POOLS = 6
TRADE_POOLS = 3
NET = {"solana": "solana", "base": "base", "ethereum": "eth", "bsc": "bsc", "arbitrum": "arbitrum"}
GT = "https://api.geckoterminal.com/api/v2"


class Budget:
    def __init__(self, stamps=None, limit=LIMIT, window=WINDOW):
        self.stamps = list(stamps or [])
        self.limit = limit
        self.window = window

    def allow(self, now=None):
        now = time.time() if now is None else now
        self.stamps = [t for t in self.stamps if now - t < self.window]
        if len(self.stamps) >= self.limit:
            return False
        self.stamps.append(now)
        return True


def parse_ohlcv(payload):
    rows = ((payload or {}).get("data") or {}).get("attributes", {}).get("ohlcv_list") or []
    candles = []
    for row in rows:
        if not row or len(row) < 6:
            continue
        ts, o, h, low, c, v = row[:6]
        candles.append({"t": int(ts), "o": float(o), "h": float(h), "l": float(low), "c": float(c), "v": float(v)})
    candles.sort(key=lambda x: x["t"])
    return candles


def parse_trades(payload):
    out = []
    for item in (payload or {}).get("data") or []:
        attr = item.get("attributes") or {}
        kind = (attr.get("kind") or "").lower()
        try:
            usd = float(attr.get("volume_in_usd") or 0)
        except (TypeError, ValueError):
            usd = 0.0
        ts = attr.get("block_timestamp") or attr.get("block_number") or 0
        if isinstance(ts, str):
            try:
                ts = int(time.mktime(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")))
            except ValueError:
                ts = 0
        out.append({"t": int(ts or 0), "side": "buy" if "buy" in kind else "sell", "usd": usd})
    return out


def _get(url, timeout):
    response = data._session.get(url, timeout=timeout)
    if response.status_code == 429:
        return None, "429"
    response.raise_for_status()
    return response.json(), None


def _rank(markets):
    rows = []
    for market in markets.values():
        if market.get("kind") != "dex":
            continue
        if (market.get("liq") or 0) < 40000:
            continue
        if market.get("chain") not in NET or not market.get("pair"):
            continue
        rows.append(market)
    rows.sort(key=lambda m: (m.get("vol_m5") or 0, m.get("liq") or 0), reverse=True)
    return rows


def attach(st, cfg, markets, client=None):
    """Henter lys til de tykkeste puljer og handler til de første få. Deler cachen."""
    stats = {"pools": 0, "calls": 0, "trades": 0, "skipped": 0, "note": ""}
    if getattr(cfg, "offline", False):
        stats["note"] = "offline"
        return stats
    budget = Budget(st.get("gt_budget") or [])
    cache = st.setdefault("ohlcv_cache", {})
    now = time.time()
    ranked = _rank(markets)
    held = []
    for acct in st.get("accounts", {}).values():
        for pos in acct.get("positions") or []:
            market = markets.get(pos.get("key"))
            if market and market not in held:
                held.append(market)
    chosen = []
    for market in held + ranked:
        if market in chosen:
            continue
        chosen.append(market)
        if len(chosen) >= OHLCV_POOLS:
            break
    timeout = min(getattr(cfg, "http_timeout", 20), 12)
    for market in chosen:
        net = NET[market["chain"]]
        pool = market["pair"]
        market.setdefault("candles", {})
        got = True
        for tf, path, agg, limit in (("m5", "minute", 5, 120), ("h1", "hour", 1, 80), ("h4", "hour", 4, 60)):
            key = f"{market['chain']}:{pool}:{tf}"
            hit = cache.get(key)
            if hit and now - hit["ts"] < 75:
                market["candles"][tf] = hit["candles"]
                continue
            if not budget.allow(now):
                stats["skipped"] += 1
                stats["note"] = "geckoterminal-budget 25/min"
                got = False
                break
            url = (
                f"{GT}/networks/{net}/pools/{pool}/ohlcv/{path}"
                f"?aggregate={agg}&limit={limit}&currency=usd"
            )
            try:
                payload, err = _get(url, timeout)
            except Exception as exc:  # noqa: BLE001
                logger.event("SKANNER", "lys-fejl", str(exc)[:120], coin=market.get("symbol") or "—", mode="live")
                stats["calls"] += 1
                got = False
                break
            stats["calls"] += 1
            if err or payload is None:
                stats["note"] = err or "tomt svar"
                got = False
                break
            candles = parse_ohlcv(payload)
            cache[key] = {"ts": now, "candles": candles}
            market["candles"][tf] = candles
        if got:
            stats["pools"] += 1
        if stats["note"] == "geckoterminal-budget 25/min":
            break
    for market in chosen[:TRADE_POOLS]:
        if not budget.allow(now):
            stats["skipped"] += 1
            stats["note"] = "geckoterminal-budget 25/min"
            break
        url = f"{GT}/networks/{NET[market['chain']]}/pools/{market['pair']}/trades"
        try:
            payload, err = _get(url, timeout)
        except Exception as exc:  # noqa: BLE001
            logger.event("SKANNER", "handler-fejl", str(exc)[:120], coin=market.get("symbol") or "—", mode="live")
            stats["calls"] += 1
            continue
        stats["calls"] += 1
        if err or payload is None:
            continue
        market["trades"] = parse_trades(payload)
        stats["trades"] += 1
    # gammelt cache-skrald
    for key in list(cache):
        if now - cache[key].get("ts", 0) > 600:
            del cache[key]
    st["gt_budget"] = budget.stamps[-LIMIT:]
    return stats


def context(st, cfg, markets, client=None):
    """BTC/ETH/SOL og dominans. Ét CoinGecko-kald, cachet."""
    ctx = {
        "board": [],
        "hot_names": [],
        "btc_h1": None,
        "btc_fast": None,
        "sol_h1": None,
        "btc_dom_change": None,
        "rotation": None,
        "meme_avg": None,
        "cycle": {},
    }
    rows = [m for m in markets.values() if m.get("kind") == "dex" and m.get("symbol")]
    board = []
    for market in rows:
        h1 = (market.get("candles") or {}).get("h1") or []
        if len(h1) >= 7 and h1[-7]["c"]:
            ret = (h1[-1]["c"] / h1[-7]["c"] - 1) * 100
        else:
            ret = market.get("ch_h1") or 0
        board.append((market["symbol"], ret))
    ctx["board"] = board
    hot = sorted(rows, key=lambda m: m.get("vol_h24") or 0, reverse=True)[:8]
    ctx["hot_names"] = [m["symbol"] for m in hot]
    meme = [m.get("ch_h1") or 0 for m in rows if (m.get("liq") or 0) >= 40000]
    if meme:
        ctx["meme_avg"] = sum(meme) / len(meme)
    if getattr(cfg, "offline", False):
        return ctx
    cache = st.setdefault("cg_cache", {})
    now = time.time()
    if now - cache.get("ts", 0) > 300:
        try:
            prices = data.get_json(
                "https://api.coingecko.com/api/v3/simple/price?ids="
                "bitcoin,ethereum,solana,dogecoin,pepe,bonk,shiba-inu"
                "&vs_currencies=usd&include_24hr_change=true",
                min(getattr(cfg, "http_timeout", 15), 12),
                retries=0,
            )
            global_ = data.get_json(
                "https://api.coingecko.com/api/v3/global",
                min(getattr(cfg, "http_timeout", 15), 12),
                retries=0,
            )
            cache["prices"] = prices
            cache["global"] = global_
            cache["ts"] = now
        except Exception as exc:  # noqa: BLE001
            logger.event("SKANNER", "coingecko", str(exc)[:120], coin="—", mode="live")
    prices = cache.get("prices") or {}
    hist = st.setdefault("cg_hist", [])
    snap = {k: (prices.get(k) or {}).get("usd") for k in ("bitcoin", "ethereum", "solana", "dogecoin", "pepe", "bonk", "shiba-inu")}
    if any(snap.values()):
        hist.append([now, snap])
        del hist[:-20]
    if len(hist) >= 2 and hist[0][1].get("bitcoin") and hist[-1][1].get("bitcoin"):
        ctx["btc_fast"] = (hist[-1][1]["bitcoin"] / hist[0][1]["bitcoin"] - 1) * 100
    btc = prices.get("bitcoin") or {}
    sol = prices.get("solana") or {}
    eth = prices.get("ethereum") or {}
    if btc.get("usd_24h_change") is not None:
        ctx["btc_h1"] = btc["usd_24h_change"] / 6  # groft time-skøn fra 24t, når der ikke er lys
    if sol.get("usd_24h_change") is not None:
        ctx["sol_h1"] = sol["usd_24h_change"] / 6
    dom = ((cache.get("global") or {}).get("data") or {}).get("market_cap_percentage") or {}
    prev_dom = cache.get("btc_dom")
    if dom.get("btc") is not None:
        if prev_dom is not None:
            ctx["btc_dom_change"] = dom["btc"] - prev_dom
        cache["btc_dom"] = dom["btc"]
    btc_ch = btc.get("usd_24h_change") or 0
    eth_ch = eth.get("usd_24h_change") or 0
    if ctx.get("btc_dom_change") is not None and ctx["btc_dom_change"] < 0 and eth_ch > btc_ch:
        ctx["rotation"] = "alts"
    cycle = {}
    for key, symbol in (("dogecoin", "DOGE"), ("pepe", "PEPE"), ("bonk", "BONK"), ("shiba-inu", "SHIB")):
        change = (prices.get(key) or {}).get("usd_24h_change")
        if change is not None:
            cycle[symbol] = change
    ctx["cycle"] = cycle
    return ctx
