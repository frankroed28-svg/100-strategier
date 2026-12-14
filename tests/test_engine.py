from types import SimpleNamespace

from krypto.engine import close, open_pos, partial
from krypto.equity import new_account


def _cfg():
    return SimpleNamespace(base_slippage_pct=0.0, slippage_jitter_pct=0.0, fee_pct=0.5, missing_exit_ticks=3)


def _arm():
    return SimpleNamespace(
        name="trend", label="Trend-følger", market="dex", signal="trend",
        sl_pct=8.0, tp_pct=18.0, slip_cap=5.0, tp1_frac=0.5,
    )


def _market(price=10.0):
    return {
        "price": price, "liq": 1_000_000_000, "chain": "solana", "token": "abc",
        "symbol": "NED", "url": "", "dex": "raydium",
    }


def test_flat_roundtrip_loses_about_the_fees(data_dir):
    cfg, arm = _cfg(), _arm()
    for side in ("long", "short"):
        acct = new_account("trend", 1000)
        pos = open_pos(acct, _market(), 100, arm, cfg, "test", {}, side=side)
        assert pos is not None
        if side == "short":
            assert "PAPIR-SHORT" in pos["entry_reason"]
            assert pos["paper_short"] is True
        pnl, _pct, _summary = close(acct, pos, _market(), cfg, "test-luk", 1)
        assert -1.3 < pnl < -0.7
        assert acct["positions"] == []


def test_short_profits_when_price_falls(data_dir):
    cfg, arm = _cfg(), _arm()
    acct = new_account("trend", 1000)
    pos = open_pos(acct, _market(10), 100, arm, cfg, "test", {}, side="short")
    pnl, _pct, _summary = close(acct, pos, _market(8), cfg, "mål +18%", 1)
    assert pnl > 10


def test_partial_then_close_matches_realized_pnl(data_dir):
    cfg, arm = _cfg(), _arm()
    acct = new_account("mellem", 1000)
    start = acct["cash"]
    pos = open_pos(acct, _market(10), 100, arm, cfg, "test", {}, side="long")
    partial(acct, pos, 0.5, _market(11), cfg, "mål +18%: sælger 50%")
    close(acct, pos, _market(11), cfg, "test-luk", 1)
    assert acct["positions"] == []
    assert abs((acct["cash"] - start) - acct["realized_pnl"]) < 0.05
