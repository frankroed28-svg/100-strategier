from krypto.learner import select_blocks


def test_blocks_only_after_minimum_sample():
    table = {"kæde": {"solana": {"n": 7, "mean": -20}}}
    assert select_blocks(table, 8, -8.0) == {}
    table["kæde"]["solana"]["n"] = 8
    blocked = select_blocks(table, 8, -8.0)
    assert "kæde=solana" in blocked
    assert blocked["kæde=solana"]["n"] == 8
