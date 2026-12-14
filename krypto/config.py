"""Konfiguration. PAPIRPENGE. Ingen nøgler, ingen wallets, ingen rigtige ordrer.

Globale nøgler kan overstyres i data/config.json (flad JSON).
Strategiparametre i data/arms.json: {"mellem": {"risk_pct": 3}}.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("KRYPTO_DATA_DIR", ROOT / "data"))

DEFAULTS = {
    "version": 1,
    "offline": False,
    "start_balance_live": 1000.0,
    # Aktive spot-strategier. Mellem-pool er hovedstrategien og har den største konto.
    # Polymarket er deaktiveret indtil Frank beslutter: flag fra, allokering 0.
    "polymarket_enabled": False,
    "allowed_strategies": ["mellem", "dyk", "trend"],
    "balances": {
        "mellem": 2000.0,
        "dyk": 700.0,
        "trend": 700.0,
        "polymarket": 0.0,
    },
    "guard_min_liq": 40000,
    "guard_blocks_before_halt": 3,
    "guard_halt_window_h": 24,
    "chains": ["solana", "base", "ethereum", "bsc", "arbitrum"],
    "watchlist_max": 150,
    "gecko_calls_per_tick": 4,
    "watchlist_ttl_h": 24,
    "watchlist_min_liq": 5000,
    "quote_symbols": ["SOL", "WSOL", "WETH", "ETH", "USDC", "USDT", "WBNB", "BNB", "DAI", "USD1"],
    "max_security_checks_per_tick": 10,
    "sec_cache_min": 20,
    "liqhist_len": 20,
    "fee_pct": 0.5,  # pr. side, simuleret
    "base_slippage_pct": 0.3,
    "slippage_jitter_pct": 0.3,
    "missing_exit_ticks": 3,
    "regime_cache_min": 5,
    "learner_discount": 0.97,
    "learner_min_trades": 3,
    "learner_switch_min": 30,
    "learner_default_arm": "mellem",
    "learner_arms": ["mellem", "dyk", "trend"],
    "feature_min_samples": 8,
    "feature_block_expectancy": -8.0,
    "kelly_fraction": 0.25,
    "daily_loss_limit_pct": 3.0,
    "max_drawdown_pct": 10.0,
    "prelive_min_trades": 8,
    "prelive_min_pf": 1.3,
    "post_watch_ticks": 6,
    "cleanup_holdout_frac": 0.30,
    "cleanup_min_decision": 8,
    "cleanup_min_retest": 4,
    "cleanup_fail_pf": 1.0,
    "cleanup_stop_tight_frac": 0.5,
    "http_timeout": 20,
    "memecoin_min_liq": 40000,
    "event_log_max_lines": 5000,
    "test_start": "2026-12-14T21:45:00+01:00",
    "test_end": "2026-12-21T21:45:00+01:00",
}

# Fælles strategi-felter. Hver strategi overskriver det, den skal.
ARM_BASE = {
    "label": "",
    "desc": "",
    "family": "trend",
    "family_label": "Trend",
    "market": "dex",  # dex | polymarket
    "signal": "mid_trend",
    "min_liq": 40000,
    "max_liq": 2_000_000,
    "min_age_min": 30,
    "max_age_h": 96,
    "min_fdv": 50000,
    "max_fdv": 20_000_000,
    "max_fdv_liq": 50,
    "vol24_liq_min": 0.3,
    "vol24_liq_max": 40,
    "h1_txns_min": 30,
    "h1_sells_min": 8,
    "liq_trend_min": 0.85,
    "top10_max": 35.0,
    "insiders_max": 0,
    "creator_pct_max": 6.0,
    "sol_score_max": 40,
    "lp_locked_min": 80.0,
    "evm_tax_max": 5.0,
    "holders_min": 120,
    "require_no_authority": True,
    "regime_min": 35,
    "risk_pct": 2.0,
    "assumed_stop_loss_pct": 8.0,
    "max_pos_pct": 8.0,
    "max_open": 2,
    "max_total_pct": 24.0,
    "max_pos_liq_pct": 1.0,
    "slip_cap": 2.5,
    "min_pos_usd": 10,
    "sl_pct": 8.0,
    "tp_pct": 18.0,
    "sl_points": 0.0,
    "tp_points": 0.0,
    "price_min": 0.22,
    "price_max": 0.48,
    "pm_min_change": 0.01,
    "tp1_frac": 0.5,
    "be_after_tp1": True,
    "trail_act_pct": 18.0,
    "trail_pct": 10.0,
    "stale_min": 40,
    "stale_gain_pct": 4.0,
    "time_stop_min": 180,
    "liq_drain_pct": 30.0,
    "liq_tick_drop_pct": 15.0,
    "cooldown_min": 90,
    "allow_short": False,
}

ARMS = {
    "mellem": {
        "label": "Mellem-pool-trend",
        "family": "trend",
        "family_label": "Trend",
        "desc": "Hovedstrategi. Mellemstore puljer fra ca. 40.000 $ i op- eller nedtrend. Største papirkonto. Shorts er kun simulerede.",
        "signal": "mid_trend",
        "min_liq": 40000,
        "max_liq": 800_000,
        "min_age_min": 30,
        "max_age_h": 96,
        "allow_short": True,
        "risk_pct": 4.0,
        "assumed_stop_loss_pct": 8.0,
        "max_pos_pct": 14.0,
        "max_open": 4,
        "max_total_pct": 50.0,
        "max_pos_liq_pct": 1.0,
        "slip_cap": 3.0,
        "sl_pct": 8.0,
        "tp_pct": 18.0,
        "trail_act_pct": 18.0,
        "trail_pct": 10.0,
        "regime_min": 35,
    },
    "dyk": {
        "label": "Dyk i optrend",
        "family": "tilbagefald",
        "family_label": "Tilbagefald",
        "desc": "Køber et kort dyk mens 1-times- og 24-timers-trenden stadig peger op. Kun lang.",
        "signal": "dip",
        "min_liq": 40000,
        "min_age_min": 60,
        "max_age_h": 72,
        "allow_short": False,
        "risk_pct": 2.0,
        "assumed_stop_loss_pct": 6.0,
        "max_pos_pct": 8.0,
        "max_open": 2,
        "max_total_pct": 24.0,
        "sl_pct": 6.0,
        "tp_pct": 14.0,
        "trail_act_pct": 14.0,
        "trail_pct": 8.0,
        "stale_min": 30,
        "stale_gain_pct": 3.0,
        "time_stop_min": 120,
        "regime_min": 30,
    },
    "trend": {
        "label": "Trend-følger",
        "family": "trend",
        "family_label": "Trend",
        "desc": "Følger en etableret trend på ældre tokens, både op og ned. Shorts er papir-simulerede.",
        "signal": "trend",
        "min_liq": 40000,
        "min_age_min": 120,
        "max_age_h": 336,
        "allow_short": True,
        "risk_pct": 2.2,
        "assumed_stop_loss_pct": 8.0,
        "max_pos_pct": 9.0,
        "max_open": 3,
        "max_total_pct": 27.0,
        "sl_pct": 8.0,
        "tp_pct": 18.0,
        "trail_act_pct": 18.0,
        "trail_pct": 10.0,
        "stale_min": 60,
        "stale_gain_pct": 3.0,
        "time_stop_min": 360,
        "regime_min": 40,
    },
    "polymarket": {
        "label": "Polymarket",
        "family": "forudsigelse",
        "family_label": "Forudsigelse",
        "desc": "Deaktiveret indtil Frank beslutter. Modulet er her, men flaget er fra og allokeringen er 0. Ingen handler.",
        "market": "polymarket",
        "signal": "polymarket",
        "min_liq": 8000,
        "max_liq": 50_000_000,
        "allow_short": False,
        "risk_pct": 1.0,
        "assumed_stop_loss_pct": 12.0,
        "max_pos_pct": 30.0,
        "max_open": 2,
        "max_total_pct": 60.0,
        "max_pos_liq_pct": 0.5,
        "slip_cap": 2.0,
        "min_pos_usd": 8,
        "sl_pct": 12.0,
        "tp_pct": 25.0,
        "sl_points": 0.05,
        "tp_points": 0.12,
        "price_min": 0.22,
        "price_max": 0.48,
        "pm_min_change": 0.01,
        "tp1_frac": 1.0,
        "be_after_tp1": False,
        "trail_act_pct": 100.0,
        "trail_pct": 20.0,
        "stale_min": 240,
        "stale_gain_pct": 2.0,
        "time_stop_min": 1440,
        "liq_drain_pct": 50.0,
        "liq_tick_drop_pct": 40.0,
        "cooldown_min": 180,
        "regime_min": 0,
        "holders_min": 0,
        "lp_locked_min": 0,
        "require_no_authority": False,
    },
}


def _roundtrip_fee(fee_pct):
    return 2.0 * float(fee_pct)


def validate_arm(arm, fee_pct):
    """Målet skal være mindst 2× stopafstanden og ligge over de simulerede gebyrer."""
    rt = _roundtrip_fee(fee_pct)
    name = arm.get("label") or arm.get("name") or "?"
    if arm.get("market") == "polymarket":
        sl = float(arm["sl_points"])
        tp = float(arm["tp_points"])
        if sl <= 0 or tp + 1e-12 < 2 * sl:
            raise ValueError(f"{name}: mål {tp} skal være mindst 2× stop {sl}")
        pct = tp / float(arm["price_max"]) * 100.0
        if pct <= rt:
            raise ValueError(f"{name}: mål {pct:.2f}% ligger ikke over gebyr {rt:.2f}%")
        return
    sl = float(arm["sl_pct"])
    tp = float(arm["tp_pct"])
    if sl <= 0 or tp + 1e-12 < 2 * sl:
        raise ValueError(f"{name}: mål {tp}% skal være mindst 2× stop {sl}%")
    if tp <= rt:
        raise ValueError(f"{name}: mål {tp}% ligger ikke over gebyr {rt:.2f}%")


def load():
    from .catalog import extra_arms, extra_names

    cfg = dict(DEFAULTS)
    path = DATA_DIR / "config.json"
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    overrides = {}
    arms_path = DATA_DIR / "arms.json"
    if arms_path.exists():
        overrides = json.loads(arms_path.read_text(encoding="utf-8"))
    balances = dict(cfg.get("balances") or {})
    allowed = list(cfg.get("allowed_strategies") or [])
    for name in extra_names():
        balances.setdefault(name, 500.0)
        if name not in allowed:
            allowed.append(name)
    cfg["balances"] = balances
    cfg["allowed_strategies"] = allowed
    defs = dict(ARMS)
    defs.update(extra_arms())
    arms = {}
    for name, raw in defs.items():
        data = dict(ARM_BASE)
        data.update(raw)
        data.update(overrides.get(name, {}))
        data["name"] = name
        validate_arm(data, cfg["fee_pct"])
        arms[name] = SimpleNamespace(**data)
    if not cfg.get("polymarket_enabled"):
        cfg["polymarket_enabled"] = False
        balances = dict(cfg.get("balances") or {})
        balances["polymarket"] = 0.0
        cfg["balances"] = balances
        allowed = [n for n in cfg.get("allowed_strategies") or [] if n != "polymarket"]
        cfg["allowed_strategies"] = allowed
    cfg["learner_arms"] = [n for n in cfg["allowed_strategies"] if n != "polymarket"]
    cfg["arms"] = arms
    if os.environ.get("KRYPTO_OFFLINE") == "1":
        cfg["offline"] = True
    return SimpleNamespace(**cfg)
