from krypto import liqbook
from krypto.config import load


def _market(liq=140_000, price=1.01):
    return {"key": "solana:flat", "kind": "dex", "liq": liq, "price": price}


def test_needs_six_hour_history_and_flat_price(data_dir):
    now = 2_000_000.0
    history = {}
    ok, _note = liqbook.entry_ok(_market(), history, now)
    assert ok is False

    liqbook.record(history, "solana:flat", now - 2 * 3600, 100_000, 1.0)
    ok, _note = liqbook.entry_ok(_market(), history, now)
    assert ok is False

    liqbook.record(history, "solana:flat", now - 6 * 3600, 100_000, 1.0)
    ok, note = liqbook.entry_ok(_market(), history, now)
    assert ok is True
    assert "30" in note or "40" in note

    ok, _note = liqbook.entry_ok(_market(liq=120_000), history, now)
    assert ok is False
    ok, _note = liqbook.entry_ok(_market(price=1.05), history, now)
    assert ok is False
    ok, _note = liqbook.entry_ok(_market(liq=30_000), history, now)
    assert ok is False


def test_picks_closest_sample_and_prunes_old(data_dir):
    now = 3_000_000.0
    history = {}
    liqbook.record(history, "solana:flat", now - 6.4 * 3600, 50_000, 1.0)
    liqbook.record(history, "solana:flat", now - 6.0 * 3600, 100_000, 1.0)
    liqbook.record(history, "solana:flat", now - 30 * 3600, 10, 1.0)
    history = liqbook.prune(history, now)
    assert all(now - row[0] <= 24 * 3600 for row in history["solana:flat"])
    ref = liqbook.reference(history, "solana:flat", now)
    assert ref[1] == 100_000
    saved = liqbook.record_markets({"solana:flat": {"kind": "dex", "liq": 140_000, "price": 1.0, "key": "solana:flat"}}, now)
    assert saved["solana:flat"][-1][1] == 140_000
    assert (data_dir / "liq_history.json").exists()


def test_arm_is_long_only_with_eight_and_four(data_dir):
    cfg = load()
    assert len(cfg.allowed_strategies) == 50
    arm = cfg.arms["liqflat"]
    assert arm.label == "Likviditet stiger, pris flad"
    assert arm.allow_short is False
    assert arm.sl_pct == 4 and arm.tp_pct == 8
    assert arm.tp_pct >= 2 * arm.sl_pct
    assert arm.min_liq == 40000
    assert arm.time_stop_min == 24 * 60
    assert cfg.balances["liqflat"] == 500
    assert arm.family_label == "Likviditet"
