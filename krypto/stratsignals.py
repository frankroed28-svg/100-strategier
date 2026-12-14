"""Signaler for de 46 nye strategier. Lys og kontekst deles."""
from __future__ import annotations

import math

from . import indicators as I
from . import liqbook

FNS = {}
EXAMPLES = {}


def _reg(name):
    def wrap(fn):
        FNS[name] = fn
        return fn
    return wrap


def _ex(name, side):
    def wrap(fn):
        EXAMPLES[name] = lambda: (*fn(), side)
        return fn
    return wrap


def _bars(closes, vol=1000, wick=0.004, start=0):
    out = []
    for i, c in enumerate(closes):
        c = float(c)
        out.append({
            "t": (start + i) * 300,
            "o": c * (1 - wick),
            "h": c * (1 + wick),
            "l": c * (1 - wick),
            "c": c,
            "v": vol if not isinstance(vol, list) else vol[i],
        })
    return out


def _mkt(**kw):
    base = {
        "kind": "dex", "chain": "solana", "symbol": "MEME", "quote": "SOL",
        "price": 1, "liq": 120_000, "pair": "pool", "is_new": False,
        "ch_m5": 0, "ch_h1": 0, "ch_h24": 0, "vol_ratio": 1,
        "buys_m5": 10, "sells_m5": 10, "buys_h1": 40, "sells_h1": 40,
        "vol_m5": 5000, "vol_h1": 20000, "vol_h24": 100000,
    }
    base.update(kw)
    if "candles" not in base and "m5" in kw:
        base["candles"] = {"m5": kw.pop("m5")}
    return base


def _c(market, tf="m5"):
    return (market.get("candles") or {}).get(tf) or []


def _closes(candles):
    return [c["c"] for c in candles]


def evaluate(market, arm, ctx=None):
    ctx = ctx or {}
    fn = FNS.get(arm.signal)
    if fn is None:
        return False, [], "long", {}
    ok, flags, side = fn(market, ctx)
    if not ok:
        return False, [], "long", {}
    if side == "short" and not getattr(arm, "allow_short", False):
        return False, [], "long", {}
    if side == "short":
        flags = list(flags) + ["PAPIR-SHORT (simuleret)"]
    return True, flags, side, {}


@_reg("supertrend")
def sig_supertrend(market, ctx):
    c = _c(market)
    if len(c) < 210:
        return False, [], "long"
    closes = _closes(c)
    direction = I.supertrend_dir(c)
    strength = I.adx(c)
    trend = I.ema(closes, 200)
    if direction is None or strength is None or trend is None or strength < 18:
        return False, [], "long"
    if direction == 1 and closes[-1] > trend:
        return True, [f"supertrend op ADX {strength:.0f}"], "long"
    if direction == -1 and closes[-1] < trend:
        return True, [f"supertrend ned ADX {strength:.0f}"], "short"
    return False, [], "long"


@_reg("utbot")
def sig_utbot(market, ctx):
    c = _c(market)
    if len(c) < 20:
        return False, [], "long"
    period, key = 10, 1.5
    direction = 1
    trail = c[period]["c"]
    prev = None
    prev_close = c[period]["c"]
    for i in range(period, len(c)):
        a = I.atr(c[: i + 1], period) or 0
        close = c[i]["c"]
        if direction == 1:
            trail = max(trail, close - key * a) if prev is not None else close - key * a
            if close < trail:
                direction = -1
                trail = close + key * a
        else:
            trail = min(trail, close + key * a)
            if close > trail:
                direction = 1
                trail = close - key * a
        prev = direction
        prev_close = close
    # genberegn sidste skift: kør to sidste retninger
    dirs = []
    direction = 1
    trail = c[period]["c"]
    for i in range(period, len(c)):
        a = I.atr(c[: i + 1], period) or 0
        close = c[i]["c"]
        if direction == 1:
            ntrail = max(trail, close - key * a)
            if close < ntrail:
                direction = -1
                ntrail = close + key * a
            trail = ntrail
        else:
            ntrail = min(trail, close + key * a)
            if close > ntrail:
                direction = 1
                ntrail = close - key * a
            trail = ntrail
        dirs.append(direction)
    if len(dirs) < 2:
        return False, [], "long"
    if dirs[-1] == 1 and dirs[-2] == -1:
        return True, ["UT Bot kryds op"], "long"
    if dirs[-1] == -1 and dirs[-2] == 1:
        return True, ["UT Bot kryds ned"], "short"
    return False, [], "long"


@_reg("ichimoku")
def sig_ichimoku(market, ctx):
    c = _c(market)
    tk = I.ichimoku_tk(c)
    flow = I.mfi(c)
    if not tk or flow is None:
        return False, [], "long"
    pt, pk, t, k = tk
    if pt <= pk and t > k and flow > 50:
        return True, [f"TK-kryds op MFI {flow:.0f}"], "long"
    if pt >= pk and t < k and flow < 50:
        return True, [f"TK-kryds ned MFI {flow:.0f}"], "short"
    return False, [], "long"


@_reg("atrlinje")
def sig_atrlinje(market, ctx):
    c = _c(market)
    if len(c) < 25:
        return False, [], "long"
    lows = [x["l"] for x in c[-20:]]
    slope = (lows[-1] - lows[0]) / 20
    closes = _closes(c)
    a = I.atr(c) or 0
    mid = I.sma(closes, 20)
    if mid is None:
        return False, [], "long"
    if slope > 0 and closes[-1] > mid + 0.2 * a:
        return True, ["ATR-trendlinje op"], "long"
    if slope < 0 and closes[-1] < mid - 0.2 * a:
        return True, ["ATR-trendlinje ned"], "short"
    return False, [], "long"


@_reg("emabaand")
def sig_emabaand(market, ctx):
    c = _c(market)
    closes = _closes(c)
    if len(closes) < 210:
        return False, [], "long"
    emas = [I.ema(closes, n) for n in (8, 13, 21, 34, 55, 200)]
    if any(v is None for v in emas):
        return False, [], "long"
    if all(emas[i] > emas[i + 1] for i in range(4)) and closes[-1] > emas[5]:
        return True, ["EMA-bånd stablet op"], "long"
    if all(emas[i] < emas[i + 1] for i in range(4)) and closes[-1] < emas[5]:
        return True, ["EMA-bånd stablet ned"], "short"
    return False, [], "long"


@_reg("smakryds")
def sig_smakryds(market, ctx):
    closes = _closes(_c(market))
    if len(closes) < 25:
        return False, [], "long"
    f_prev, f = I.sma(closes[:-1], 9), I.sma(closes, 9)
    s_prev, s = I.sma(closes[:-1], 21), I.sma(closes, 21)
    if None in (f_prev, f, s_prev, s):
        return False, [], "long"
    if f_prev <= s_prev and f > s:
        return True, ["SMA 9 krydser over 21"], "long"
    if f_prev >= s_prev and f < s:
        return True, ["SMA 9 krydser under 21"], "short"
    return False, [], "long"


@_reg("macd")
def sig_macd(market, ctx):
    closes = _closes(_c(market))
    hist = I.macd_hist(closes)
    slow = I.ema(closes, 50)
    if hist is None or slow is None:
        return False, [], "long"
    prev, cur = hist
    if cur > 0 and closes[-1] > slow:
        return True, ["MACD over nul over EMA50"], "long"
    if cur < 0 and closes[-1] < slow:
        return True, ["MACD under nul under EMA50"], "short"
    return False, [], "long"


@_reg("mtf")
def sig_mtf(market, ctx):
    candles = market.get("candles") or {}
    votes = []
    for tf in ("m5", "h1", "h4"):
        c = candles.get(tf) or []
        closes = _closes(c)
        line = I.ema(closes, 20)
        if line is None:
            return False, [], "long"
        votes.append(closes[-1] > line)
    if all(votes):
        return True, ["5m 1t 4t enige op"], "long"
    if not any(votes):
        return True, ["5m 1t 4t enige ned"], "short"
    return False, [], "long"


@_reg("knn")
def sig_knn(market, ctx):
    closes = _closes(_c(market))
    if len(closes) < 50:
        return False, [], "long"
    feats = []
    for i in range(20, len(closes)):
        feats.append((i, I.rsi(closes[: i + 1], 14), I.roc(closes[: i + 1], 5)))
    cur = feats[-1]
    labeled = []
    horizon = 4
    for i, r, o in feats[:-horizon]:
        if r is None or o is None or cur[1] is None or cur[2] is None:
            continue
        if i + horizon >= len(closes):
            continue
        dist = math.log1p(abs(cur[1] - r)) + math.log1p(abs(cur[2] - o))
        labeled.append((dist, 1 if closes[i + horizon] > closes[i] else -1))
    if len(labeled) < 8:
        return False, [], "long"
    labeled.sort()
    vote = sum(v for _, v in labeled[:8])
    if vote >= 4:
        return True, [f"kNN stemme {vote}"], "long"
    if vote <= -4:
        return True, [f"kNN stemme {vote}"], "short"
    return False, [], "long"


@_reg("kobere")
def sig_kobere(market, ctx):
    b5, s5 = market.get("buys_m5") or 0, market.get("sells_m5") or 0
    b1, s1 = market.get("buys_h1") or 0, market.get("sells_h1") or 0
    if b5 > s5 * 1.4 and b1 > s1:
        return True, [f"køb/salg 5m {b5}/{s5}"], "long"
    if s5 > b5 * 1.4 and s1 > b1:
        return True, [f"salg/køb 5m {s5}/{b5}"], "short"
    return False, [], "long"


@_reg("rocvol")
def sig_rocvol(market, ctx):
    c = _c(market)
    closes = _closes(c)
    change = I.roc(closes, 12)
    vols = [x.get("v") or 0 for x in c]
    avg = I.sma(vols, 20)
    if change is None or avg is None or avg <= 0:
        return False, [], "long"
    if change > 2 and vols[-1] > avg * 1.5:
        return True, [f"ROC {change:.1f}% med volumen"], "long"
    if change < -2 and vols[-1] > avg * 1.5:
        return True, [f"ROC {change:.1f}% med volumen"], "short"
    return False, [], "long"


@_reg("tvarsnit")
def sig_tvarsnit(market, ctx):
    board = ctx.get("board") or []
    if len(board) < 4:
        return False, [], "long"
    ordered = sorted(board, key=lambda x: x[1], reverse=True)
    n = max(1, len(ordered) // 5)
    symbol = market.get("symbol")
    if any(s == symbol and r > 0 for s, r in ordered[:n]):
        return True, ["top af tværsnit"], "long"
    if any(s == symbol and r < 0 for s, r in ordered[-n:]):
        return True, ["bund af tværsnit"], "short"
    return False, [], "long"


@_reg("likrev")
def sig_likrev(market, ctx):
    liq = market.get("liq") or 0
    h1 = market.get("ch_h1") or 0
    m5 = market.get("ch_m5") or 0
    if liq >= 150_000 and h1 > 3 and m5 > 0:
        return True, [f"tyk pulje momentum 1t {h1:.0f}%"], "long"
    if liq >= 150_000 and h1 < -3 and m5 < 0:
        return True, [f"tyk pulje ned 1t {h1:.0f}%"], "short"
    if 40_000 <= liq < 80_000 and h1 > 18:
        return True, [f"tynd pulje fade {h1:.0f}%"], "short"
    if 40_000 <= liq < 80_000 and h1 < -15:
        return True, [f"tynd pulje vending {h1:.0f}%"], "long"
    return False, [], "long"


@_reg("volbreak")
def sig_volbreak(market, ctx):
    c = _c(market)
    if len(c) < 22:
        return False, [], "long"
    prior_high = max(x["h"] for x in c[-21:-1])
    prior_low = min(x["l"] for x in c[-21:-1])
    avg = I.sma([x["v"] for x in c[:-1]], 20) or 0
    if avg and c[-1]["c"] > prior_high and c[-1]["v"] > avg * 2:
        return True, ["volumen-breakout op"], "long"
    if avg and c[-1]["c"] < prior_low and c[-1]["v"] > avg * 2:
        return True, ["volumen-breakout ned"], "short"
    return False, [], "long"


@_reg("bbsqueeze")
def sig_bbsqueeze(market, ctx):
    c = _c(market)
    closes = _closes(c)
    if len(closes) < 25:
        return False, [], "long"
    tight = False
    for end in range(len(closes) - 5, len(closes) - 1):
        band = I.bollinger(closes[:end], 20, 2)
        if not band or band[0] == 0:
            continue
        if (band[1] - band[2]) / band[0] < 0.08:
            tight = True
    band = I.bollinger(closes, 20, 2)
    if not tight or not band:
        return False, [], "long"
    if closes[-1] > band[1]:
        return True, ["squeeze-udbrud op"], "long"
    if closes[-1] < band[2]:
        return True, ["squeeze-udbrud ned"], "short"
    return False, [], "long"


@_reg("sqzmom")
def sig_sqzmom(market, ctx):
    c = _c(market)
    if len(c) < 30:
        return False, [], "long"
    prev_c, cur_c = c[:-1], c
    bb_p, kc_p = I.bollinger(_closes(prev_c)), I.keltner(prev_c)
    bb = I.bollinger(_closes(cur_c))
    if not bb_p or not kc_p or not bb:
        return False, [], "long"
    inside = bb_p[1] < kc_p[1] and bb_p[2] > kc_p[2]
    if inside and cur_c[-1]["c"] > bb[1]:
        return True, ["squeeze sluppet op"], "long"
    if inside and cur_c[-1]["c"] < bb[2]:
        return True, ["squeeze sluppet ned"], "short"
    return False, [], "long"


@_reg("atr15")
def sig_atr15(market, ctx):
    c = _c(market)
    if len(c) < 16:
        return False, [], "long"
    window = c[-4:-1]
    if c[-1]["c"] > max(x["h"] for x in window):
        return True, ["15m-brud op"], "long"
    if c[-1]["c"] < min(x["l"] for x in window):
        return True, ["15m-brud ned"], "short"
    return False, [], "long"


@_reg("donchian")
def sig_donchian(market, ctx):
    ch = I.donchian(_c(market), 20)
    if not ch:
        return False, [], "long"
    close = _c(market)[-1]["c"]
    if close > ch[0]:
        return True, ["Donchian-brud op"], "long"
    if close < ch[1]:
        return True, ["Donchian-brud ned"], "short"
    return False, [], "long"


@_reg("turtle")
def sig_turtle(market, ctx):
    c = _c(market)
    if len(c) < 23:
        return False, [], "long"
    ch_now = I.donchian(c, 20)
    ch_prev = I.donchian(c[:-1], 20)
    if not ch_now or not ch_prev:
        return False, [], "long"
    if c[-2]["c"] <= ch_prev[0] < c[-1]["c"]:
        return True, ["turtle-indgang op"], "long"
    if c[-2]["c"] >= ch_prev[1] > c[-1]["c"]:
        return True, ["turtle-indgang ned"], "short"
    return False, [], "long"


@_reg("ath")
def sig_ath(market, ctx):
    c = _c(market)
    if len(c) < 30:
        return False, [], "long"
    if c[-1]["c"] > max(x["h"] for x in c[:-1]):
        return True, ["ny højeste i vinduet"], "long"
    return False, [], "long"


@_reg("vwap35")
def sig_vwap35(market, ctx):
    c = _c(market)
    if len(c) < 15:
        return False, [], "long"
    band = I.vwap_bands(c)
    if not band:
        return False, [], "long"
    vwap = band[0]
    dipped = any(x["l"] <= vwap * 0.65 for x in c[-12:-1])
    prev = I.vwap_bands(c[:-1])
    if dipped and prev and c[-2]["c"] < prev[0] <= c[-1]["c"]:
        return True, ["VWAP genvundet efter -35%"], "long"
    return False, [], "long"


@_reg("fald15")
def sig_fald15(market, ctx):
    c = _c(market)
    if len(c) < 4:
        return False, [], "long"
    top = max(x["h"] for x in c[-3:])
    if top and c[-1]["c"] <= top * 0.985:
        return True, ["-1,5% fra 15m-top"], "long"
    return False, [], "long"


@_reg("bbdip")
def sig_bbdip(market, ctx):
    closes = _closes(_c(market))
    band = I.bollinger(closes)
    strength = I.rsi(closes)
    if not band or strength is None:
        return False, [], "long"
    if closes[-1] <= band[2] and strength < 40:
        return True, ["nedre Bollinger"], "long"
    return False, [], "long"


@_reg("spikefade")
def sig_spikefade(market, ctx):
    c = _c(market, "h1") or _c(market)
    closes = _closes(c)
    if len(closes) < 21:
        return False, [], "long"
    mid = I.sma(closes[:-1], 20)
    sd = I.stdev(closes[:-1], 20)
    if mid is None or not sd:
        return False, [], "long"
    if closes[-1] > mid + 3 * sd:
        return True, ["1t-spike over 3σ"], "short"
    return False, [], "long"


@_reg("takerrev")
def sig_takerrev(market, ctx):
    trades = market.get("trades") or []
    c = _c(market)
    if len(trades) < 3 or len(c) < 4:
        return False, [], "long"
    buy = sum(t["usd"] for t in trades if t.get("side") == "buy")
    sell = sum(t["usd"] for t in trades if t.get("side") == "sell")
    if buy > sell * 3 and c[-1]["c"] < c[-4]["c"]:
        return True, ["taker-køb vender ned"], "short"
    if sell > buy * 3 and c[-1]["c"] > c[-4]["c"]:
        return True, ["taker-salg vender op"], "long"
    return False, [], "long"


@_reg("swingvwap")
def sig_swingvwap(market, ctx):
    c = _c(market)
    closes = _closes(c)
    if len(c) < 55:
        return False, [], "long"
    line = I.ema(closes, 50)
    band = I.vwap_bands(c)
    if line is None or not band:
        return False, [], "long"
    vwap = band[0]
    if closes[-1] > line and c[-1]["l"] <= vwap * 1.005 and closes[-1] >= vwap:
        return True, ["pullback til VWAP"], "long"
    return False, [], "long"


@_reg("vwapband")
def sig_vwapband(market, ctx):
    c = _c(market)
    band = I.vwap_bands(c) if len(c) >= 10 else None
    if not band:
        return False, [], "long"
    close = c[-1]["c"]
    if close < band[2]:
        return True, ["under VWAP-bånd"], "long"
    if close > band[1]:
        return True, ["over VWAP-bånd"], "short"
    return False, [], "long"


def _swing_lows(values, left=2):
    found = []
    for i in range(left, len(values) - left):
        window = values[i - left:i + left + 1]
        if values[i] == min(window):
            found.append(i)
    return found


@_reg("rsidiv")
def sig_rsidiv(market, ctx):
    closes = _closes(_c(market))
    if len(closes) < 30:
        return False, [], "long"
    rsis = []
    for i in range(15, len(closes)):
        val = I.rsi(closes[: i + 1], 14)
        rsis.append(50 if val is None else val)
    # align rsis with closes[15:]
    prices = closes[15:]
    lows = _swing_lows(prices)
    if len(lows) >= 2:
        a, b = lows[-2], lows[-1]
        if prices[b] < prices[a] and rsis[b] > rsis[a]:
            return True, ["positiv RSI-divergens"], "long"
    highs = _swing_lows([-p for p in prices])
    if len(highs) >= 2:
        a, b = highs[-2], highs[-1]
        if prices[b] > prices[a] and rsis[b] < rsis[a]:
            return True, ["negativ RSI-divergens"], "short"
    return False, [], "long"


@_reg("rsi2")
def sig_rsi2(market, ctx):
    closes = _closes(_c(market))
    if len(closes) < 210:
        return False, [], "long"
    fast = I.rsi(closes, 2)
    slow = I.ema(closes, 200)
    if fast is None or slow is None:
        return False, [], "long"
    if fast < 10 and closes[-1] > slow:
        return True, [f"RSI2 {fast:.0f} over EMA200"], "long"
    if fast > 90 and closes[-1] < slow:
        return True, [f"RSI2 {fast:.0f} under EMA200"], "short"
    return False, [], "long"


@_reg("vol7x")
def sig_vol7x(market, ctx):
    ratio = market.get("vol_ratio")
    if ratio is None or ratio < 7:
        return False, [], "long"
    if (market.get("ch_m5") or 0) >= 0:
        return True, [f"volumen {ratio:.1f}x"], "long"
    return True, [f"volumen {ratio:.1f}x ned"], "short"


@_reg("hvaler")
def sig_hvaler(market, ctx):
    trades = market.get("trades") or []
    big = [t for t in trades if t.get("side") == "buy" and t.get("usd", 0) >= 5000]
    if len(big) < 3:
        return False, [], "long"
    times = sorted(t["t"] for t in big)
    if times[-1] - times[-3] <= 120:
        return True, ["3 store køb på 2 min"], "long"
    return False, [], "long"


@_reg("volz")
def sig_volz(market, ctx):
    vols = [x.get("v") or 0 for x in _c(market)]
    if len(vols) < 22:
        return False, [], "long"
    mid = I.sma(vols[:-1], 20)
    sd = I.stdev(vols[:-1], 20)
    if not mid or not sd:
        return False, [], "long"
    z = (vols[-1] - mid) / sd
    if z < 2:
        return False, [], "long"
    if _c(market)[-1]["c"] >= _c(market)[-1]["o"]:
        return True, [f"volumen z {z:.1f}"], "long"
    return True, [f"volumen z {z:.1f} ned"], "short"


def _delta_series(candles):
    out = []
    for c in candles:
        sign = 1 if c["c"] >= c["o"] else -1
        out.append(sign * (c.get("v") or 0))
    return out


@_reg("cvdpres")
def sig_cvdpres(market, ctx):
    c = _c(market)
    deltas = _delta_series(c)
    if len(deltas) < 22:
        return False, [], "long"
    cvd = []
    total = 0
    for d in deltas:
        total += d
        cvd.append(total)
    changes = [cvd[i] - cvd[i - 1] for i in range(1, len(cvd))]
    mid = I.sma(changes[:-1], 20)
    sd = I.stdev(changes[:-1], 20)
    if not sd:
        return False, [], "long"
    z = (changes[-1] - mid) / sd
    if z >= 2:
        return True, [f"CVD z {z:.1f}"], "long"
    if z <= -2:
        return True, [f"CVD z {z:.1f}"], "short"
    return False, [], "long"


@_reg("pumpfade")
def sig_pumpfade(market, ctx):
    c = _c(market)
    if not c:
        return False, [], "long"
    last = c[-1]
    wick = last["h"] > last["c"] * 1.03 and last["c"] < last["h"] * 0.97
    if (market.get("ch_h1") or 0) >= 35 and wick:
        return True, [f"pump {market['ch_h1']:.0f}% fade"], "short"
    return False, [], "long"


@_reg("cvddiv")
def sig_cvddiv(market, ctx):
    c = _c(market)
    if len(c) < 20:
        return False, [], "long"
    deltas = _delta_series(c)
    cvd = []
    total = 0.0
    for d in deltas:
        total += d
        cvd.append(total)
    prices = _closes(c)
    highs = _swing_idx(prices, high=True)
    if len(highs) >= 2:
        a, b = highs[-2], highs[-1]
        if prices[b] > prices[a] and cvd[b] < cvd[a]:
            return True, ["CVD-divergens top"], "short"
    lows = _swing_idx(prices, high=False)
    if len(lows) >= 2:
        a, b = lows[-2], lows[-1]
        if prices[b] < prices[a] and cvd[b] > cvd[a]:
            return True, ["CVD-divergens bund"], "long"
    return False, [], "long"


def _swing_idx(values, high=False):
    found = []
    src = [-v for v in values] if high else values
    for i in range(2, len(src) - 2):
        if src[i] == min(src[i - 2:i + 3]):
            found.append(i)
    return found


@_reg("stille")
def sig_stille(market, ctx):
    c = _c(market)
    if len(c) < 25:
        return False, [], "long"
    closes = _closes(c)
    change = I.roc(closes, 20)
    vols = [x["v"] for x in c]
    if change is None:
        return False, [], "long"
    quiet = I.sma(vols[-10:], 10) < I.sma(vols[-20:-10], 10)
    if quiet and 0.4 <= change <= 6 and closes[-1] > closes[-5]:
        return True, [f"stille plus {change:.1f}%"], "long"
    return False, [], "long"


@_reg("voltor")
def sig_voltor(market, ctx):
    ratio = market.get("vol_ratio") or 0
    if ratio >= 3 and (market.get("ch_m5") or 0) > 1:
        return True, [f"pump volumen {ratio:.1f}x"], "long"
    return False, [], "long"


@_reg("btclag")
def sig_btclag(market, ctx):
    btc = ctx.get("btc_h1")
    if btc is None or btc < 1:
        return False, [], "long"
    lag = market.get("ch_h1") or 0
    if -1 <= lag < btc * 0.4:
        return True, [f"BTC {btc:.1f}% mønt {lag:.1f}%"], "long"
    return False, [], "long"


@_reg("folger")
def sig_folger(market, ctx):
    move = ctx.get("btc_fast")
    if move is None or move < 0.25:
        return False, [], "long"
    if (market.get("ch_m5") or 0) < 0.15:
        return True, [f"BTC {move:.2f}% halter"], "long"
    return False, [], "long"


@_reg("rotation")
def sig_rotation(market, ctx):
    if ctx.get("rotation") in ("alts", "memes"):
        return True, [f"rotation {ctx['rotation']}"], "long"
    return False, [], "long"


@_reg("sollead")
def sig_sollead(market, ctx):
    sol = ctx.get("sol_h1")
    if market.get("chain") != "solana" or sol is None or sol < 2:
        return False, [], "long"
    lag = market.get("ch_h1") or 0
    if lag < sol * 0.5:
        return True, [f"SOL {sol:.1f}% mønt {lag:.1f}%"], "long"
    return False, [], "long"


@_reg("memestyrke")
def sig_memestyrke(market, ctx):
    avg = ctx.get("meme_avg")
    if avg is None:
        return False, [], "long"
    h1 = market.get("ch_h1") or 0
    if h1 > avg + 2:
        return True, [f"stærkere end snit {avg:.1f}%"], "long"
    if h1 < avg - 4:
        return True, [f"svagere end snit {avg:.1f}%"], "short"
    return False, [], "long"


@_reg("memealarm")
def sig_memealarm(market, ctx):
    score = 0
    if (market.get("liq") or 0) >= 40_000:
        score += 1
    if (market.get("buys_m5") or 0) > (market.get("sells_m5") or 0):
        score += 1
    if (market.get("ch_m5") or 0) > 1:
        score += 1
    if (market.get("vol_ratio") or 0) >= 2:
        score += 1
    if (market.get("ch_h1") or 0) > 0:
        score += 1
    if score >= 4:
        return True, [f"alarm {score}/5"], "long"
    return False, [], "long"


@_reg("memecyklus")
def sig_memecyklus(market, ctx):
    cycle = ctx.get("cycle") or {}
    order = ["DOGE", "PEPE", "BONK", "SHIB"]
    symbol = (market.get("symbol") or "").upper()
    if symbol not in order:
        return False, [], "long"
    idx = order.index(symbol)
    if idx == 0:
        return False, [], "long"
    prev = cycle.get(order[idx - 1])
    own = market.get("ch_h1") if market.get("ch_h1") is not None else cycle.get(symbol)
    if prev is None or own is None:
        return False, [], "long"
    if prev >= 5 and own < 2:
        return True, [f"{order[idx - 1]} fører {symbol}"], "long"
    return False, [], "long"


@_reg("altdom")
def sig_altdom(market, ctx):
    dom = ctx.get("btc_dom_change")
    if dom is None:
        return False, [], "long"
    h1 = market.get("ch_h1") or 0
    if dom <= -0.15 and h1 > 1:
        return True, [f"dominans {dom:.2f} alt {h1:.1f}%"], "long"
    if dom >= 0.2 and h1 > 8:
        return True, [f"dominans stiger, fade {h1:.0f}%"], "short"
    return False, [], "long"


@_reg("liqflat")
def sig_liqflat(market, ctx):
    ok, note = liqbook.entry_ok(market, ctx.get("liq_history") or {}, ctx.get("now") or 0)
    if ok:
        return True, [note], "long"
    return False, [], "long"


@_reg("copycat")
def sig_copycat(market, ctx):
    if not market.get("is_new"):
        return False, [], "long"
    symbol = (market.get("symbol") or "").upper()
    for hot in ctx.get("hot_names") or []:
        name = hot.upper()
        if not name or symbol == name:
            continue
        if name in symbol or (len(symbol) >= 3 and symbol in name):
            return True, [f"kopi af {name}"], "short"
    return False, [], "long"


def _rise(n=240, start=1.0, step=0.01):
    return [start + i * step for i in range(n)]


def _market_with(closes, tf="m5", **kw):
    candles = _bars(closes, vol=kw.pop("vol", 1000))
    market = _mkt(**kw)
    market.setdefault("candles", {})
    market["candles"][tf] = candles
    market["price"] = closes[-1]
    return market


# --- eksempler til test ---
def _build_examples():
    def supertrend():
        return _market_with(_rise(240, 1, 0.02), wick=0.01), {}

    def utbot():
        closes = [10 - i * 0.05 for i in range(25)] + [8.7, 8.6, 12.5]
        return _market_with(closes), {}

    def ichimoku():
        closes = [8] * 30 + [12] * 9
        return _market_with(closes, vol=5000), {}

    def atrlinje():
        return _market_with(_rise(40, 1, 0.05)), {}

    def emabaand():
        return _market_with(_rise(240, 1, 0.03)), {}

    def smakryds():
        closes = [10] * 40 + [10.4]
        return _market_with(closes), {}

    def macd():
        closes = [10] * 60 + [10 + i * 0.12 for i in range(1, 30)]
        return _market_with(closes), {}

    def mtf():
        up = _rise(40, 1, 0.05)
        market = _mkt()
        market["candles"] = {"m5": _bars(up), "h1": _bars(up, start=1000), "h4": _bars(up, start=5000)}
        return market, {}

    def knn():
        return _market_with(_rise(80, 1, 0.03)), {}

    def kobere():
        return _mkt(buys_m5=40, sells_m5=10, buys_h1=120, sells_h1=40), {}

    def rocvol():
        closes = [10] * 20 + [10 + i * 0.15 for i in range(1, 16)]
        vols = [100] * (len(closes) - 1) + [800]
        return _market_with(closes, vol=vols), {}

    def tvarsnit():
        return _mkt(symbol="TOP"), {"board": [("TOP", 12), ("A", 2), ("B", 1), ("C", 0), ("D", -3)]}

    def likrev():
        return _mkt(liq=200_000, ch_h1=6, ch_m5=1), {}

    def volbreak():
        closes = [10] * 25 + [12]
        vols = [100] * 25 + [500]
        return _market_with(closes, vol=vols), {}

    def bbsqueeze():
        closes = [10 + (0.01 if i % 2 == 0 else -0.01) for i in range(24)] + [11.2]
        return _market_with(closes, wick=0.001), {}

    def sqzmom():
        closes = [10 + (0.02 if i % 2 == 0 else -0.02) for i in range(32)] + [11.5]
        return _market_with(closes, wick=0.002), {}

    def atr15():
        closes = [10, 10.1, 10.05, 10.2, 10.15, 10.3, 10.25, 10.4, 10.35, 10.5, 10.45, 10.6, 10.55, 10.7, 10.6, 11.2]
        return _market_with(closes), {}

    def donchian():
        closes = [10] * 21 + [11]
        return _market_with(closes), {}

    def turtle():
        closes = [10] * 24 + [11]
        return _market_with(closes), {}

    def ath():
        closes = _rise(40, 1, 0.1)
        return _market_with(closes), {}

    def vwap35():
        highs = [10] * 9
        dump = [6, 5.5, 6.2]
        back = [7, 9, 10.5]
        closes = highs + dump + back
        vols = [1000] * 9 + [100] * 3 + [200, 200, 200]
        return _market_with(closes, vol=vols, wick=0.02), {}

    def fald15():
        market = _market_with([10, 10.2, 10.4, 10.25])
        market["candles"]["m5"][-1]["h"] = 10.5
        market["candles"]["m5"][-1]["c"] = 10.3
        return market, {}

    def bbdip():
        closes = [10] * 20 + [8.5]
        return _market_with(closes), {}

    def spikefade():
        closes = [10 + (0.05 if i % 2 == 0 else -0.05) for i in range(20)] + [16]
        return _market_with(closes, tf="h1"), {}

    def takerrev():
        market = _market_with([10, 10.4, 10.2, 10.0, 9.7])
        market["trades"] = [
            {"t": 1, "side": "buy", "usd": 9000},
            {"t": 2, "side": "buy", "usd": 8000},
            {"t": 3, "side": "sell", "usd": 500},
        ]
        return market, {}

    def swingvwap():
        closes = _rise(60, 1, 0.02)
        market = _market_with(closes)
        # sidste bar rører tæt på en lavere vwap ved at have et dybt low
        market["candles"]["m5"][-1]["l"] = 0.5
        return market, {}

    def vwapband():
        closes = [10] * 15 + [6]
        vols = [1000] * 15 + [10]
        return _market_with(closes, vol=vols), {}

    def rsidiv():
        # to bunde, den anden lavere i pris men blidere fald så RSI kan stige
        closes = [10, 9.5, 9, 8.2, 8.6, 9, 8.8, 8.4, 8.5, 8.7, 8.3, 8.6, 9, 8.9, 8.7, 8.8]
        # byg en længere serie med et hårdt fald og et blødt lavere fald
        # hårdt første fald, derefter en lavere bund med svagere RSI-fald
        closes = [30] * 18 + [28, 25, 22, 20, 23, 26, 28, 27, 26, 25, 24, 23, 22, 21, 20.2, 19.6, 20.2, 20.8, 21]
        return _market_with(closes), {}

    def rsi2():
        closes = _rise(210, 1, 0.02)
        closes[-2] = closes[-3] * 0.9
        closes[-1] = closes[-2] * 0.85
        return _market_with(closes), {}

    def vol7x():
        return _mkt(vol_ratio=8, ch_m5=2), {}

    def hvaler():
        return _mkt(trades=[
            {"t": 1000, "side": "buy", "usd": 6000},
            {"t": 1040, "side": "buy", "usd": 7000},
            {"t": 1100, "side": "buy", "usd": 8000},
        ]), {}

    def volz():
        vols = [90 if i % 2 == 0 else 110 for i in range(25)] + [900]
        closes = [10] * 26
        return _market_with(closes, vol=vols), {}

    def cvdpres():
        closes = [10 + i * 0.01 for i in range(30)]
        vols = [100] * 28 + [5000, 8000]
        return _market_with(closes, vol=vols), {}

    def pumpfade():
        market = _market_with([10, 10.2, 14], ch_h1=40)
        last = market["candles"]["m5"][-1]
        last["h"] = 16
        last["c"] = 13.5
        last["o"] = 12
        return market, {}

    def cvddiv():
        # første top med stor volumen, anden højere pris med lille volumen
        closes = [10] * 10 + [11, 12.5, 14, 13, 11, 12.2, 13.4, 14.6, 14.4, 14.5, 14.7]
        vols = [50] * 10 + [100, 3000, 4000, 200, 9000, 30, 25, 20, 15, 15, 15]
        market = _market_with(closes, vol=vols)
        for i in range(1, len(closes)):
            if closes[i] < closes[i - 1]:
                bar = market["candles"]["m5"][i]
                bar["o"] = bar["c"] * 1.04
                bar["v"] = max(bar["v"], 4000)
        return market, {}

    def stille():
        closes = [10 + i * 0.015 for i in range(30)]
        vols = [500 - i * 12 for i in range(30)]
        return _market_with(closes, vol=vols), {}

    def voltor():
        return _mkt(vol_ratio=4, ch_m5=3), {}

    def btclag():
        return _mkt(ch_h1=0.2), {"btc_h1": 3.0}

    def folger():
        return _mkt(ch_m5=0.0), {"btc_fast": 0.4}

    def rotation():
        return _mkt(), {"rotation": "alts"}

    def sollead():
        return _mkt(chain="solana", ch_h1=0.4), {"sol_h1": 4.0}

    def memestyrke():
        return _mkt(ch_h1=8), {"meme_avg": 2.0}

    def memealarm():
        return _mkt(liq=80_000, buys_m5=20, sells_m5=8, ch_m5=2, vol_ratio=3, ch_h1=2), {}

    def memecyklus():
        return _mkt(symbol="PEPE", ch_h1=0.4), {"cycle": {"DOGE": 8, "PEPE": 0.4, "BONK": 0, "SHIB": 0}}

    def altdom():
        return _mkt(ch_h1=3), {"btc_dom_change": -0.3}

    def copycat():
        return _mkt(symbol="BONK2", is_new=True), {"hot_names": ["BONK", "PEPE"]}

    def liqflat():
        now = 2_000_000.0
        market = _mkt(liq=140_000, price=1.01)
        market["key"] = "solana:flat"
        hist = {"solana:flat": [[now - 6 * 3600, 100_000, 1.0]]}
        return market, {"liq_history": hist, "now": now}

    mapping = {
        "supertrend": supertrend, "utbot": utbot, "ichimoku": ichimoku, "atrlinje": atrlinje,
        "emabaand": emabaand, "smakryds": smakryds, "macd": macd, "mtf": mtf, "knn": knn,
        "kobere": kobere, "rocvol": rocvol, "tvarsnit": tvarsnit, "likrev": likrev,
        "volbreak": volbreak, "bbsqueeze": bbsqueeze, "sqzmom": sqzmom, "atr15": atr15,
        "donchian": donchian, "turtle": turtle, "ath": ath, "vwap35": vwap35, "fald15": fald15,
        "bbdip": bbdip, "spikefade": spikefade, "takerrev": takerrev, "swingvwap": swingvwap,
        "vwapband": vwapband, "rsidiv": rsidiv, "rsi2": rsi2, "vol7x": vol7x, "hvaler": hvaler,
        "volz": volz, "cvdpres": cvdpres, "pumpfade": pumpfade, "cvddiv": cvddiv, "stille": stille,
        "voltor": voltor, "btclag": btclag, "folger": folger, "rotation": rotation, "sollead": sollead,
        "memestyrke": memestyrke, "memealarm": memealarm,         "memecyklus": memecyklus, "altdom": altdom,
        "copycat": copycat, "liqflat": liqflat,
    }
    shorts = {"spikefade", "takerrev", "pumpfade", "copycat", "cvddiv"}
    for name, fn in mapping.items():
        EXAMPLES[name] = (fn, "short" if name in shorts else "long")


_build_examples()
