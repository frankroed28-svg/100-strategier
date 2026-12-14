"""De 46 nye skygge-strategier. De tre oprindelige ligger i config.ARMS."""
from __future__ import annotations

# (id, label, family, family_label, short?, sl, tp, dry_exit?, desc)
_ROWS = [
    ("supertrend", "Supertrend + EMA200", "trend", "Trend", True, 8, 18, False, "Supertrend med EMA200 og ADX-filter. Lang og papir-short."),
    ("utbot", "UT Bot ATR-trailing", "trend", "Trend", True, 8, 18, False, "ATR-trailing som skifter side når kursen krydser sporet."),
    ("ichimoku", "Ichimoku TK-kryds + MFI", "trend", "Trend", True, 8, 18, False, "Tenkan/Kijun-kryds bekræftet med MFI."),
    ("atrlinje", "ATR-trendlinje", "trend", "Trend", True, 8, 18, False, "Stigende bund med kurs over snit plus ATR."),
    ("emabaand", "EMA-bånd 8/13/21/34/55", "trend", "Trend", True, 8, 18, False, "EMA-bånd stablet og kurs over EMA200."),
    ("smakryds", "SMA-kryds", "trend", "Trend", True, 8, 18, False, "SMA 9 krydser SMA 21."),
    ("macd", "MACD + EMA-filter", "trend", "Trend", True, 8, 18, False, "MACD-histogram krydser nul over EMA50."),
    ("mtf", "Multi-tidsramme-enighed", "trend", "Trend", True, 8, 18, False, "5m, 1t og 4t peger samme vej."),
    ("knn", "Lorentzian kNN", "trend", "Trend", True, 8, 18, False, "Nærmeste naboer på RSI og ROC med Lorentzian-afstand."),
    ("kobere", "Flere købere end sælgere", "momentum", "Momentum", True, 8, 18, False, "Køb dominerer salg på 5m og 1t."),
    ("rocvol", "Rate-of-change + volumen", "momentum", "Momentum", True, 8, 18, False, "ROC bekræftet af volumen over snittet."),
    ("tvarsnit", "Tværsnits-momentum", "momentum", "Momentum", True, 8, 18, False, "Toppen eller bunden af 1-6 timers afkast."),
    ("likrev", "Likvid momentum / illikvid vending", "momentum", "Momentum", True, 8, 18, False, "Følg momentum i tykke puljer, vend tynde."),
    ("volbreak", "Volumen-breakout", "breakout", "Breakout", True, 8, 18, False, "Brud med volumen, ATR-spor som udgang."),
    ("bbsqueeze", "Bollinger-squeeze breakout", "breakout", "Breakout", True, 8, 18, False, "Smalt bånd der bryder ud."),
    ("sqzmom", "Squeeze Momentum", "breakout", "Breakout", True, 8, 18, False, "Bollinger inde i Keltner, så udbrud."),
    ("atr15", "ATR-breakout 15 min", "breakout", "Breakout", True, 8, 18, False, "Brud over de seneste 15 minutter."),
    ("donchian", "Donchian-kanal", "breakout", "Breakout", True, 8, 18, False, "Brud på 20-perioders kanal."),
    ("turtle", "Turtle-regler", "breakout", "Breakout", True, 8, 20, False, "Første brud på 20-dages-kanalen."),
    ("ath", "ATH-brud", "breakout", "Breakout", False, 8, 18, False, "Ny højeste kurs i vinduet. Kun lang."),
    ("vwap35", "Dip-reclaim af VWAP efter -35%", "meanrev", "Mean-reversion", False, 7, 16, False, "Dybt under VWAP og tilbage over. Kun lang."),
    ("fald15", "Fald fra 15-min top", "meanrev", "Mean-reversion", False, 6, 14, False, "Køb efter ca. 1,5% fald fra 15-minutters toppen."),
    ("bbdip", "Bollinger nedre bånd-dip", "meanrev", "Mean-reversion", False, 6, 14, False, "Kurs ved nedre bånd. Kun lang."),
    ("spikefade", "Spike-fade 3σ", "meanrev", "Mean-reversion", True, 7, 16, False, "1-times spike over 3 standardafvigelser. Papir-short."),
    ("takerrev", "15-min vending efter taker-flow", "meanrev", "Mean-reversion", True, 7, 16, False, "Aggressivt købsflow der vender ned. Papir-short."),
    ("swingvwap", "Swing-VWAP-pullback", "meanrev", "Mean-reversion", False, 6, 14, False, "Optendens tilbagetræk til VWAP."),
    ("vwapband", "VWAP-bånd", "meanrev", "Mean-reversion", True, 6, 14, False, "Uden for 2σ-båndet om VWAP."),
    ("rsidiv", "RSI-divergens", "meanrev", "Mean-reversion", True, 7, 16, False, "Pris og RSI er uenige om en ny top eller bund."),
    ("rsi2", "RSI2", "meanrev", "Mean-reversion", True, 6, 14, False, "RSI(2) ekstrem og kurs stadig over eller under EMA200."),
    ("vol7x", "Volumen 7x", "volumen", "Volumen", True, 8, 18, False, "Volumen mindst 7 gange det normale."),
    ("hvaler", "Hvaler 3 køb", "volumen", "Volumen", False, 8, 18, False, "Tre store køb inden for to minutter."),
    ("volz", "Volumen-z-score", "volumen", "Volumen", True, 8, 18, False, "Volumen mindst 2 standardafvigelser over snittet."),
    ("cvdpres", "CVD-pres", "volumen", "Volumen", True, 8, 18, False, "Z-score af volumen-delta over 2."),
    ("pumpfade", "Pump-fade", "volumen", "Volumen", True, 8, 18, False, "Ekstrem pump med væge. Papir-short, ikke et køb."),
    ("cvddiv", "CVD-divergens", "volumen", "Volumen", True, 7, 16, False, "Pris og kumulativt delta divergens."),
    ("stille", "Stille akkumulering", "volumen", "Volumen", False, 6, 14, False, "Stille stigende kurs og faldende volumen."),
    ("voltor", "Volumen tørrer ud", "volumen", "Volumen", False, 8, 18, True, "Indgang på pump. Udgang når volumen tørrer ud."),
    ("btclag", "BTC-lead til altcoin", "cross", "Cross-asset", False, 7, 16, False, "BTC er foran, mønten halter."),
    ("folger", "BTC-følger", "cross", "Cross-asset", False, 6, 14, False, "BTC hopper mindst 0,25%, mønten er ikke fulgt med."),
    ("rotation", "Rotation BTC-ETH-alts", "cross", "Cross-asset", False, 7, 16, False, "Dominans og ETH peger på alt-rotation."),
    ("sollead", "SOL-lead", "cross", "Cross-asset", False, 7, 16, False, "SOL fører, solana-mønten halter."),
    ("memestyrke", "Memesektor relativ styrke", "cross", "Cross-asset", True, 8, 18, False, "Stærkere eller svagere end meme-snittet."),
    ("memealarm", "Meme-alarm", "cross", "Cross-asset", False, 7, 16, False, "Flere alarmbetingelser på samme tid."),
    ("memecyklus", "Meme-rally-cyklus", "cross", "Cross-asset", False, 8, 18, False, "DOGE, PEPE, BONK, SHIB i rækkefølge."),
    ("altdom", "Altcoin mod BTC-dominans", "cross", "Cross-asset", True, 7, 16, False, "Faldende dominans og stærk alt. Stigende dominans kan give papir-short."),
    ("copycat", "Fade copycat", "ovrige", "Øvrige", True, 8, 18, False, "Nyt token der kopierer et varmt navn. Papir-short."),
    ("liqflat", "Likviditet stiger, pris flad", "likviditet", "Likviditet", False, 4, 8, False,
     "Likviditet op mindst 30 % på ca. 6 timer mens prisen er inden for ±3 %. Kun lang. Kræver ca. 6 timers historik."),
]


def extra_names():
    return [row[0] for row in _ROWS]


def extra_arms():
    out = {}
    for name, label, family, family_label, short, sl, tp, dry, desc in _ROWS:
        out[name] = {
            "label": label,
            "desc": desc,
            "family": family,
            "family_label": family_label,
            "signal": name,
            "allow_short": short,
            "min_liq": 40000,
            "max_liq": 8_000_000,
            "min_age_min": 10,
            "max_age_h": 24 * 365,
            "min_fdv": 8000,
            "max_fdv": 2_000_000_000,
            "max_fdv_liq": 400,
            "vol24_liq_min": 0.02,
            "vol24_liq_max": 100,
            "h1_txns_min": 8,
            "h1_sells_min": 1,
            "holders_min": 40,
            "top10_max": 50,
            "sl_pct": float(sl),
            "tp_pct": float(tp),
            "assumed_stop_loss_pct": float(sl),
            "risk_pct": 2.0,
            "max_pos_pct": 12,
            "max_open": 2,
            "max_total_pct": 24,
            "trail_act_pct": float(tp),
            "regime_min": 0,
            "exit_dry_volume": dry,
        }
    if "liqflat" in out:
        out["liqflat"]["time_stop_min"] = 24 * 60
        out["liqflat"]["exit_liq_drop"] = True
        out["liqflat"]["stale_min"] = 24 * 60
    return out
