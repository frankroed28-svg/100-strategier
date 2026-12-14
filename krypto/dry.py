"""Faste papirmarkeder til tørkørsel. Ingen netkald."""
from __future__ import annotations


def _base(**kw):
    row = {
        "kind": "dex", "chain": "solana", "dex": "raydium", "quote": "SOL",
        "fdv": 900_000, "mcap": 900_000, "vol_m5": 8000, "vol_h1": 20000, "vol_h24": 180_000,
        "buys_m5": 20, "sells_m5": 8, "buys_h1": 90, "sells_h1": 40, "buys_h24": 400, "sells_h24": 220,
        "age_min": 180, "is_new": False, "src": ["trending"],
    }
    row.update(kw)
    row["key"] = f"{row['chain']}:{row['token']}"
    rest = max(row["vol_h1"] - row["vol_m5"], 0)
    avg = rest / 11.0
    row["vol_ratio"] = (row["vol_m5"] / avg) if avg >= 50 else None
    return row


def markets(step=0):
    step = int(step)
    mid_px = round(0.0012 * (1 + 0.012 * step), 8)
    dip_px = round(0.004 * (1 - 0.08 * step), 8)
    down_px = round(0.0008 * (1 - 0.03 * step), 8)
    rows = [
        _base(
            token="mid", symbol="MPOOL", price=mid_px, liq=120_000, url="https://dexscreener.com/solana/mid",
            ch_m5=4, ch_h1=6, ch_h24=18,
        ),
        _base(
            token="dip", symbol="DYK", chain="base", dex="aerodrome", quote="WETH", price=dip_px, liq=80_000,
            fdv=400_000, vol_h24=120_000, age_min=300, url="https://dexscreener.com/base/dip",
            ch_m5=-6, ch_h1=4, ch_h24=22, buys_m5=15, sells_m5=12, buys_h1=50, sells_h1=30,
        ),
        _base(
            token="down", symbol="NED", price=down_px, liq=150_000, fdv=2_000_000, vol_h24=220_000,
            age_min=800, url="https://dexscreener.com/solana/down",
            ch_m5=-3, ch_h1=-8, ch_h24=-22, buys_h1=40, sells_h1=100, buys_m5=8, sells_m5=18,
        ),
        _base(
            token="rug", symbol="RUG", price=0.002, liq=100_000, fdv=800_000, vol_h24=150_000,
            url="https://dexscreener.com/solana/rug", ch_m5=4, ch_h1=6, ch_h24=18,
        ),
        _base(
            token="thin", symbol="TYND", price=0.001, liq=12_000, fdv=80_000, vol_h24=18_000,
            url="https://dexscreener.com/solana/thin", ch_m5=4, ch_h1=6, ch_h24=18,
        ),
        {
            "kind": "polymarket", "chain": "polymarket", "token": "pm-btc", "symbol": "PM-BTC",
            "key": "polymarket:pm-btc", "dex": "polymarket", "quote": "USDC",
            "question": "Lukker BTC over 100k?", "price": round(0.36 + 0.01 * step, 4),
            "yes_price": round(0.36 + 0.01 * step, 4), "no_price": round(0.64 - 0.01 * step, 4),
            "yes_change": 0.03, "no_change": -0.03, "liq": 25_000, "vol_h24": 80_000,
            "vol_m5": 0, "vol_h1": 0, "fdv": 0, "ch_m5": 0, "ch_h1": 0, "ch_h24": 0,
            "buys_m5": 0, "sells_m5": 0, "buys_h1": 0, "sells_h1": 0, "age_min": None,
            "closed": False, "is_new": False, "src": ["polymarket"], "vol_ratio": None,
            "url": "https://polymarket.com/event/btc",
        },
    ]
    return {row["key"]: row for row in rows}


_GOOD = {
    "src": "dry", "top10": 18.0, "insiders": 0, "creator_pct": 1.2, "holders": 420,
    "lp_locked": 96.0, "mint_auth": False, "freeze_auth": False, "rugged": False,
    "danger": [], "score": 12, "tax": 0.0,
}
_BAD = dict(_GOOD)
_BAD["mint_auth"] = True
_BAD["top10"] = 62.0
_BAD["holders"] = 40


class DryClient:
    def __init__(self, step=0):
        self.step = step

    def ready_markets(self):
        return markets(self.step)

    def facts(self, market, cfg=None):
        if market.get("symbol") == "RUG":
            return dict(_BAD)
        return dict(_GOOD)

    def coingecko(self, cfg=None):
        return {
            "solana": {"usd": 150.0, "usd_24h_change": 1.5},
            "ethereum": {"usd": 3400.0, "usd_24h_change": 0.8},
        }
