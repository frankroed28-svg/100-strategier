from types import SimpleNamespace

from krypto import config
from krypto.equity import new_account
from krypto.sizer import size


def _cfg(**kw):
    base = dict(base_slippage_pct=0.3, slippage_jitter_pct=0.3, fee_pct=0.5)
    base.update(kw)
    return SimpleNamespace(**base)


def _arm(**kw):
    base = dict(
        risk_pct=4.0, assumed_stop_loss_pct=8.0, max_pos_pct=10.0, max_open=3,
        max_total_pct=50.0, max_pos_liq_pct=1.0, slip_cap=2.5, min_pos_usd=10.0,
        sl_pct=8.0, tp_pct=18.0,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _acct(cash=1000.0, positions=None):
    acct = new_account("test", cash)
    acct["positions"] = positions or []
    return acct


def test_max_position_cap():
    usd, note = size(_acct(), {"liq": 200_000}, _arm(), _cfg())
    assert usd == 100.0
    assert "max-position" in note


def test_liquidity_cap():
    arm = _arm(max_pos_pct=80, max_total_pct=80, slip_cap=10)
    usd, note = size(_acct(), {"liq": 20_000}, arm, _cfg())
    assert usd == 200.0
    assert "pulje-likviditet" in note


def test_slippage_shrinks_size():
    arm = _arm(max_pos_pct=80, max_total_pct=80, max_pos_liq_pct=50)
    usd, note = size(_acct(), {"liq": 8_000}, arm, _cfg())
    assert usd == 76.0
    assert "slippage-loft" in note


def test_slippage_rejects_when_room_is_below_minimum():
    arm = _arm(max_pos_pct=80, max_total_pct=80, max_pos_liq_pct=100)
    usd, note = size(_acct(), {"liq": 500}, arm, _cfg())
    assert usd == 0.0
    assert "slippage" in note


def test_cash_cap():
    arm = _arm(max_pos_pct=200, max_total_pct=200, risk_pct=40, assumed_stop_loss_pct=8, max_pos_liq_pct=10)
    usd, note = size(_acct(cash=30), {"liq": 500_000}, arm, _cfg())
    assert usd == 30.0
    assert "kontant" in note


def test_max_open_rejects():
    usd, note = size(_acct(positions=[{}, {}, {}]), {"liq": 100_000}, _arm(), _cfg())
    assert usd == 0.0
    assert "åbne" in note


def test_targets_are_at_least_twice_the_stop_and_above_fees(data_dir):
    cfg = config.load()
    fee = 2 * cfg.fee_pct
    assert cfg.polymarket_enabled is False
    assert cfg.balances["polymarket"] == 0
    for name, arm in cfg.arms.items():
        if arm.market == "polymarket":
            assert arm.tp_points >= 2 * arm.sl_points
            assert arm.tp_points / arm.price_max * 100 > fee
        else:
            assert arm.tp_pct >= 2 * arm.sl_pct
            assert arm.tp_pct > fee
            assert arm.min_liq >= 40000
        assert name in {"mellem", "dyk", "trend", "polymarket"}
