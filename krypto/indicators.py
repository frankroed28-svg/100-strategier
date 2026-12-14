"""Rene Python-indikatorer. Ingen numpy."""
from __future__ import annotations

import math


def sma(values, n):
    if values is None or len(values) < n or n <= 0:
        return None
    return sum(values[-n:]) / n


def ema(values, n):
    if values is None or len(values) < n or n <= 0:
        return None
    k = 2 / (n + 1)
    e = sum(values[:n]) / n
    for v in values[n:]:
        e = v * k + e * (1 - k)
    return e


def ema_pair(values, n):
    """Sidste og næstsidste EMA, så et kryds kan ses."""
    if values is None or len(values) < n + 1:
        return None, None
    return ema(values[:-1], n), ema(values, n)


def stdev(values, n):
    if values is None or len(values) < n:
        return None
    window = values[-n:]
    mid = sum(window) / n
    var = sum((x - mid) ** 2 for x in window) / n
    return math.sqrt(var)


def roc(values, n):
    if values is None or len(values) <= n or not values[-n - 1]:
        return None
    return (values[-1] / values[-n - 1] - 1) * 100


def rsi(values, n=14):
    if values is None or len(values) <= n:
        return None
    gains = losses = 0.0
    for i in range(-n, 0):
        d = values[i] - values[i - 1]
        if d >= 0:
            gains += d
        else:
            losses -= d
    if losses == 0:
        return 100.0
    rs = (gains / n) / (losses / n)
    return 100 - 100 / (1 + rs)


def atr(candles, n=14):
    if not candles or len(candles) < n + 1:
        return None
    trs = []
    for i in range(1, len(candles)):
        h, low, prev = candles[i]["h"], candles[i]["l"], candles[i - 1]["c"]
        trs.append(max(h - low, abs(h - prev), abs(low - prev)))
    if len(trs) < n:
        return None
    return sum(trs[-n:]) / n


def adx(candles, n=14):
    if not candles or len(candles) < n + 2:
        return None
    plus = []
    minus = []
    trs = []
    for i in range(1, len(candles)):
        up = candles[i]["h"] - candles[i - 1]["h"]
        down = candles[i - 1]["l"] - candles[i]["l"]
        plus.append(up if up > down and up > 0 else 0.0)
        minus.append(down if down > up and down > 0 else 0.0)
        h, low, prev = candles[i]["h"], candles[i]["l"], candles[i - 1]["c"]
        trs.append(max(h - low, abs(h - prev), abs(low - prev)))

    def wilder(vals):
        s = sum(vals[:n])
        out = [s]
        for v in vals[n:]:
            s = s - s / n + v
            out.append(s)
        return out

    if len(trs) < n:
        return None
    tr_s, p_s, m_s = wilder(trs), wilder(plus), wilder(minus)
    dxs = []
    for tr, p, m in zip(tr_s, p_s, m_s):
        if tr <= 0:
            continue
        pdi = 100 * p / tr
        mdi = 100 * m / tr
        den = pdi + mdi
        dxs.append(0.0 if den == 0 else 100 * abs(pdi - mdi) / den)
    if not dxs:
        return None
    if len(dxs) < n:
        return dxs[-1]
    return sum(dxs[-n:]) / n


def supertrend_dir(candles, period=10, mult=3):
    if not candles or len(candles) < period + 2:
        return None
    direction = 1
    final_upper = final_lower = None
    prev_close = candles[period]["c"]
    for i in range(period, len(candles)):
        a = atr(candles[: i + 1], period)
        if not a:
            continue
        hl2 = (candles[i]["h"] + candles[i]["l"]) / 2
        upper, lower = hl2 + mult * a, hl2 - mult * a
        if final_upper is None:
            final_upper, final_lower = upper, lower
        else:
            final_upper = upper if upper < final_upper or prev_close > final_upper else final_upper
            final_lower = lower if lower > final_lower or prev_close < final_lower else final_lower
        close = candles[i]["c"]
        if direction == 1 and close < final_lower:
            direction = -1
        elif direction == -1 and close > final_upper:
            direction = 1
        prev_close = close
    return direction


def bollinger(values, n=20, k=2):
    mid = sma(values, n)
    sd = stdev(values, n)
    if mid is None or sd is None:
        return None
    return mid, mid + k * sd, mid - k * sd


def keltner(candles, n=20, mult=1.5):
    closes = [c["c"] for c in candles]
    mid = ema(closes, n)
    a = atr(candles, n)
    if mid is None or a is None:
        return None
    return mid, mid + mult * a, mid - mult * a


def vwap_bands(candles):
    if not candles:
        return None
    pv = vol = 0.0
    typical = []
    for c in candles:
        tp = (c["h"] + c["l"] + c["c"]) / 3
        v = c.get("v") or 0
        pv += tp * v
        vol += v
        typical.append(tp)
    if vol <= 0:
        price = sum(typical) / len(typical)
        sd = stdev(typical, len(typical)) or 0
        return price, price + 2 * sd, price - 2 * sd, sd
    price = pv / vol
    sd = stdev(typical, len(typical)) or 0
    return price, price + 2 * sd, price - 2 * sd, sd


def mfi(candles, n=14):
    if not candles or len(candles) <= n:
        return None
    pos = neg = 0.0
    for i in range(-n, 0):
        tp = (candles[i]["h"] + candles[i]["l"] + candles[i]["c"]) / 3
        prev = (candles[i - 1]["h"] + candles[i - 1]["l"] + candles[i - 1]["c"]) / 3
        flow = tp * (candles[i].get("v") or 0)
        if tp >= prev:
            pos += flow
        else:
            neg += flow
    if neg == 0:
        return 100.0
    return 100 - 100 / (1 + pos / neg)


def macd_hist(values, fast=12, slow=26, signal=9):
    if values is None or len(values) < slow + signal:
        return None
    line = []
    for i in range(slow, len(values) + 1):
        f, s = ema(values[:i], fast), ema(values[:i], slow)
        if f is None or s is None:
            continue
        line.append(f - s)
    if len(line) < signal + 1:
        return None
    prev = ema(line[:-1], signal)
    cur = ema(line, signal)
    if prev is None or cur is None:
        return None
    return line[-2] - prev, line[-1] - cur


def donchian(candles, n=20):
    if not candles or len(candles) < n + 1:
        return None
    window = candles[-(n + 1):-1]
    return max(c["h"] for c in window), min(c["l"] for c in window)


def ichimoku_tk(candles):
    if not candles or len(candles) < 26:
        return None

    def mid(window):
        return (max(c["h"] for c in window) + min(c["l"] for c in window)) / 2

    tenkan = mid(candles[-9:])
    kijun = mid(candles[-26:])
    prev = (mid(candles[-10:-1]), mid(candles[-27:-1])) if len(candles) > 27 else (tenkan, kijun)
    return prev[0], prev[1], tenkan, kijun
