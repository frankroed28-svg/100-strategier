from krypto.riskguard import evaluate, excursions, judge, prelive, risk_limits


def _acct(day_start, peak, day="2026-12-14"):
    return {
        "name": "x", "day": day, "day_start_equity": day_start,
        "peak_equity": peak, "risk_block": None,
    }


def test_daily_loss_blocks_at_three_percent():
    msg = risk_limits(_acct(1000, 1000), 970, "2026-12-14", 3, 10)
    assert msg and "daglig" in msg


def test_daily_loss_allows_smaller_loss():
    assert risk_limits(_acct(1000, 1000), 971, "2026-12-14", 3, 10) is None


def test_drawdown_blocks_at_ten_percent_from_peak():
    msg = risk_limits(_acct(900, 1000), 900, "2026-12-14", 3, 10)
    assert msg and "drawdown" in msg


def test_drawdown_allows_just_under_ten_percent():
    assert risk_limits(_acct(901, 1000), 901, "2026-12-14", 3, 10) is None


def test_limits_apply_to_every_account():
    for name in ("live", "mellem", "dyk", "trend", "polymarket"):
        acct = _acct(1000, 1000)
        acct["name"] = name
        assert risk_limits(acct, 960, "2026-12-14", 3, 10)


def test_new_day_resets_daily_loss_but_not_the_peak():
    acct = _acct(1000, 1000, day="2026-12-13")
    msg = evaluate(acct, 900, "2026-12-14", 3, 10)
    assert "drawdown" in msg
    assert acct["day"] == "2026-12-14"
    assert acct["day_start_equity"] == 900


def test_prelive_requires_samples_and_profit_factor():
    small = [{"pnl_usd": 10, "setup": "a"}] * 7
    ok, why = prelive(small, 8, 1.3, "a")
    assert ok is False and "for få" in why
    weak = [{"pnl_usd": 10, "setup": "a"}] * 5 + [{"pnl_usd": -10, "setup": "a"}] * 5
    ok, why = prelive(weak, 8, 1.3)
    assert ok is False and "profitfaktor" in why
    strong = [{"pnl_usd": 13, "setup": "a"}] * 5 + [{"pnl_usd": -10, "setup": "a"}] * 5
    ok, why = prelive(strong, 8, 1.3)
    assert ok is True


def test_setup_can_fail_when_the_strategy_passes():
    bad = [{"pnl_usd": -10, "setup": "bad"}] * 8
    good = [{"pnl_usd": 30, "setup": "good"}] * 8
    ok, why = prelive(bad + good, 8, 1.3, "bad")
    assert ok is False and "bad" in why
    ok, _why = prelive(bad + good, 8, 1.3, "good")
    assert ok is True


def test_judge_stop_and_target_from_mfe_mae():
    tight = judge("long", 100, 120, 90, 8, 18, "stop-loss -8%")
    assert tight["verdict"] == "stop for stramt"
    assert tight["mfe_pct"] == 20
    assert tight["mae_pct"] == -10
    placed = judge("long", 100, 101, 90, 8, 18, "stop-loss -8%")
    assert placed["verdict"] == "stop velplaceret"
    close_target = judge("long", 100, 140, 99, 8, 18, "mål +18%")
    assert close_target["verdict"] == "mål for tæt"
    fair = judge("long", 100, 119, 97, 8, 18, "mål +18%")
    assert fair["verdict"] == "mål velplaceret"
    short = judge("short", 100, 110, 80, 8, 18, "stop-loss -8%")
    assert short["verdict"] == "stop for stramt"
    mfe, mae = excursions("short", 100, 110, 80)
    assert mfe == 20
    assert mae == -10
