from krypto.candles import Budget, parse_ohlcv, parse_trades


def test_budget_stops_at_25_per_minute():
    budget = Budget(limit=25, window=60)
    assert all(budget.allow(1000 + i * 0.01) for i in range(25))
    assert budget.allow(1000.5) is False
    assert budget.allow(1061) is True


def test_parse_ohlcv_and_trades():
    candles = parse_ohlcv({"data": {"attributes": {"ohlcv_list": [[200, 1, 2, 0.5, 1.5, 10], [100, 1, 1, 1, 1, 5]]}}})
    assert [c["t"] for c in candles] == [100, 200]
    assert candles[-1]["c"] == 1.5
    trades = parse_trades({"data": [{"attributes": {"kind": "buy", "volume_in_usd": "2500", "block_timestamp": "2026-12-14T20:00:00Z"}}]})
    assert trades[0]["side"] == "buy"
    assert trades[0]["usd"] == 2500
