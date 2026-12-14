from types import SimpleNamespace

from krypto import config, guard
from krypto.feed import read_events


def _book():
    return {"guard": {"blocks": [], "halted": {}}}


def _dex(symbol, **kw):
    market = {
        "symbol": symbol, "liq": 100_000, "price": 1.0, "kind": "dex",
        "chain": "solana", "quote": "SOL", "token": symbol.lower(),
    }
    market.update(kw)
    return market


def test_blocks_thin_pool_disabled_strategy_and_off_scope(data_dir):
    cfg = config.load()
    st = _book()
    thin = guard.inspect_signal(st, cfg, "dyk", cfg.arms["dyk"], _dex("TYND", liq=12_000), None)
    assert thin["action"] == "block"
    assert thin["code"] == "low_liq"
    assert "40000" in thin["reason"] or "40" in thin["reason"]

    pm = {
        "symbol": "PM-BTC", "kind": "polymarket", "chain": "polymarket", "quote": "USDC",
        "price": 0.36, "yes_price": 0.36, "liq": 80_000,
    }
    disabled = guard.inspect_signal(st, cfg, "polymarket", cfg.arms["polymarket"], pm, 10)
    assert disabled["action"] == "block"
    assert disabled["code"] == "disabled"
    assert "Frank" in disabled["reason"]
    assert cfg.polymarket_enabled is False
    assert cfg.balances["polymarket"] == 0.0
    assert cfg.allowed_strategies[:3] == ["mellem", "dyk", "trend"]
    assert "polymarket" not in cfg.allowed_strategies
    assert len(cfg.allowed_strategies) == 50
    assert cfg.balances["supertrend"] == 500

    housing = guard.inspect_signal(st, cfg, "dyk", cfg.arms["dyk"], _dex("HUS", kind="housing", liq=500_000), 50)
    assert housing["action"] == "block"
    assert housing["code"] == "off_scope"

    perps = guard.inspect_signal(st, cfg, "trend", cfg.arms["trend"], _dex("PERP", kind="perps"), 50)
    assert perps["action"] == "block"
    assert perps["code"] == "not_spot"

    tiny = SimpleNamespace(
        name="dyk", market="dex", min_liq=40000, min_pos_usd=10,
        tp_pct=0.2, tp_points=0, price_max=1, sl_pct=0.1,
    )
    edge = guard.inspect_signal(st, cfg, "dyk", tiny, _dex("KANT"), 100)
    assert edge["action"] == "block"
    assert edge["code"] == "edge"


def test_flag_is_written_to_the_event_log(data_dir):
    cfg = config.load()
    st = _book()
    pos = {
        "symbol": "MPOOL", "arm": "mellem", "side": "long", "entry_price": 1.0,
        "tp": 1.2, "cost_open": 100, "key": "solana:mid", "last_price": 1.01,
    }
    market = _dex("MPOOL", liq=5_000, price=1.01)
    decision = guard.inspect_position(st, cfg, "mellem", cfg.arms["mellem"], pos, market)
    assert decision["action"] == "flag"
    guard.record(st, cfg, decision)
    rows = read_events()
    assert len(rows) == 1
    event = rows[0]
    assert event["agent"] == "VAGTEN"
    assert event["action"] == "flag"
    assert event["strategy"] == "mellem"
    assert event["symbol"] == "MPOOL"
    assert event["reason"]
    assert "pulje" in event["reason"]


def test_three_distinct_blocks_halt_and_reset_clears_it(data_dir):
    cfg = config.load()
    st = _book()
    for i, symbol in enumerate(("AAA", "BBB")):
        decision = guard.inspect_signal(
            st, cfg, "dyk", cfg.arms["dyk"], _dex(symbol, kind="bolig"), 40,
        )
        assert decision["action"] == "block"
        guard.record(st, cfg, decision)
        assert "dyk" not in st["guard"]["halted"]
    third = guard.inspect_signal(st, cfg, "dyk", cfg.arms["dyk"], _dex("CCC", kind="ignition"), 40)
    guard.record(st, cfg, third)
    assert "dyk" in st["guard"]["halted"]
    assert st["guard"]["halted"]["dyk"]["until_reset"] is True
    actions = [row["action"] for row in read_events()]
    assert "block" in actions
    assert "halt" in actions
    halted = guard.inspect_signal(st, cfg, "dyk", cfg.arms["dyk"], _dex("DDD"), 40)
    assert halted["action"] == "halt"
    guard.reset(st, "dyk")
    assert "dyk" not in st["guard"]["halted"]
    again = guard.inspect_signal(st, cfg, "dyk", cfg.arms["dyk"], _dex("EEE", kind="v3"), 40)
    assert again["action"] == "block"


def test_same_symbol_does_not_count_three_times(data_dir):
    cfg = config.load()
    st = _book()
    for _ in range(3):
        decision = guard.inspect_signal(
            st, cfg, "mellem", cfg.arms["mellem"], _dex("SAMME", kind="liquidation"), 40,
        )
        guard.record(st, cfg, decision)
    assert "mellem" not in st["guard"]["halted"]
    assert len(st["guard"]["blocks"]) == 1


def test_thin_pools_do_not_halt_a_strategy_that_respects_the_floor(data_dir):
    cfg = config.load()
    st = _book()
    for symbol in ("A", "B", "C"):
        decision = guard.inspect_signal(st, cfg, "mellem", cfg.arms["mellem"], _dex(symbol, liq=8_000), None)
        assert decision["code"] == "low_liq"
        guard.record(st, cfg, decision)
    assert "mellem" not in st["guard"]["halted"]
