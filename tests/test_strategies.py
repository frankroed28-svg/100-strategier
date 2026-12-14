from types import SimpleNamespace

from krypto.catalog import extra_names
from krypto.stratsignals import EXAMPLES, FNS, evaluate


def test_every_new_strategy_fires_on_fixture_candles():
    assert set(extra_names()) == set(FNS) == set(EXAMPLES)
    assert len(extra_names()) == 47
    for name in extra_names():
        build, side = EXAMPLES[name]
        market, ctx = build()
        arm = SimpleNamespace(name=name, signal=name, allow_short=True)
        ok, flags, got, _meta = evaluate(market, arm, ctx)
        assert ok, name
        assert got == side, (name, got, side, flags)
