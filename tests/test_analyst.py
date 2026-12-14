from datetime import datetime, timedelta

from krypto import analyst, testperiod
from krypto.analyst import categorize, write_rapport


def _trade(**kw):
    base = {
        "strategy": "dyk", "symbol": "MEME", "side": "long", "entry": 1, "exit": 0.9,
        "pnl_usd": -10, "pnl_pct": -8, "hold_min": 12, "mfe_pct": 0.2, "mae_pct": -9,
        "sl_pct": 8, "tp_pct": 18, "partials": 0, "regime_entry": "neutral",
        "regime_exit": "neutral", "exit_reason": "stop-loss -8%",
    }
    base.update(kw)
    return base


def test_loss_and_win_categories():
    cases = [
        (_trade(exit_reason="LIKVIDITETSVAGT: pulje faldt 40%"), "stop ramt efter rug/likviditetsdræn"),
        (_trade(regime_entry="varm", regime_exit="kold", mfe_pct=4, mae_pct=-9), "stop ramt da regimet vendte"),
        (_trade(), "forkert indgang"),
        (_trade(exit_reason="theta-exit: flad", pnl_usd=-0.4, pnl_pct=-0.8, mfe_pct=0.3, mae_pct=-0.4), "gebyr/slippage spiste edgen"),
        (_trade(exit_reason="tids-stop 180 min", pnl_usd=-6, pnl_pct=-6, mfe_pct=1, mae_pct=-4), "timeout/flad"),
        (_trade(exit_reason="manuel stop"), "Vagten/risikovagt lukkede"),
        (_trade(pnl_usd=12, pnl_pct=18, exit_reason="mål +18%", mfe_pct=19, mae_pct=-2), "mål ramt"),
        (_trade(pnl_usd=8, pnl_pct=10, exit_reason="trailing-stop 10% fra bedste pris", mfe_pct=14, mae_pct=-1), "trailing-gevinst"),
        (_trade(pnl_usd=4, pnl_pct=6, exit_reason="breakeven-stop efter delvis gevinst", partials=1, mfe_pct=16, mae_pct=-1), "delvis mål + breakeven"),
        (_trade(pnl_usd=3, pnl_pct=4, exit_reason="tids-stop 180 min", mfe_pct=5, mae_pct=-1), "timeout med plus"),
    ]
    for trade, expected in cases:
        cat, fact = categorize(trade)
        assert cat == expected, (expected, cat, fact)
        assert trade["symbol"] in fact


def test_rapport_groups_categories(data_dir):
    from krypto.analyst import record_trade
    record_trade(_trade(strategy="mellem", symbol="AAA", pnl_usd=10, pnl_pct=12, exit_reason="mål +18%", mfe_pct=18, mae_pct=-1))
    record_trade(_trade(strategy="mellem", symbol="BBB"))
    text = write_rapport({"test_start": "2026-12-14T21:45:00+01:00", "test_end": "2026-12-21T21:45:00+01:00"})
    assert "TEST_START: 2026-12-14T21:45:00+01:00" in text
    assert "TEST_END: 2026-12-21T21:45:00+01:00" in text
    assert "Mellem-pool-trend" in text
    assert "mål ramt" in text
    assert "forkert indgang" in text
    assert "AAA" in text
    assert (data_dir / "rapport.md").exists()


def test_window_and_actions_reset(data_dir):
    from types import SimpleNamespace
    from krypto.config import load
    cfg = load()
    end = datetime.fromisoformat("2026-12-21T21:45:00+01:00")
    assert testperiod.allows(cfg, end - timedelta(minutes=1))
    assert not testperiod.allows(cfg, end)
    st = {"accounts": {"live": {"cash": 1, "positions": [{"x": 1}]}}}
    moment = datetime.fromisoformat("2026-12-14T22:05:00+01:00")
    assert testperiod.maybe_start(st, cfg, moment=moment, actions=True) is True
    assert st["test_window"]["test_start"] == "2026-12-14T22:05:00+01:00"
    assert st["accounts"]["live"]["cash"] == cfg.start_balance_live
    assert st["accounts"]["mellem"]["cash"] == 2000
    assert st["accounts"]["supertrend"]["cash"] == 500
    assert st["accounts"]["live"]["positions"] == []
    assert testperiod.maybe_start(st, cfg, moment=moment, actions=True) is False
    text, code = testperiod.status_text(cfg, end - timedelta(minutes=1))
    assert code == 0 and "TEST_START" in text and "TEST_END" in text
