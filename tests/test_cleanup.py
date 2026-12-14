from krypto.cleanup import assess, publish, removal_gate, split_trades


def _losses(n, pnl=-10):
    return [{"pnl_usd": pnl, "id": i} for i in range(n)]


def test_split_is_disjoint_prefix_and_suffix():
    trades = [{"pnl_usd": i, "id": i} for i in range(10)]
    decision, held = split_trades(trades, 0.3)
    ids_d = {t["id"] for t in decision}
    ids_h = {t["id"] for t in held}
    assert ids_d.isdisjoint(ids_h)
    assert ids_d | ids_h == set(range(10))
    assert held[-1]["id"] == 9


def test_retest_keeps_when_holdout_recovers():
    trades = _losses(10) + [{"pnl_usd": 100, "id": 100 + i} for i in range(4)]
    out = assess(trades, min_decision=8, min_retest=4, holdout_frac=0.3)
    assert out["status"] == "beholdt"
    assert "retest" in out["reason"]
    assert out["beslutning"]["n"] == 10
    assert out["beslutning"]["mean"] < 0
    assert out["retest"]["n"] == 4
    assert out["retest"]["mean"] > 0


def test_retest_confirms_removal_only_on_held_out_failure():
    out = assess(_losses(14), min_decision=8, min_retest=4, holdout_frac=0.3)
    assert out["status"] == "bekraeftet"
    assert out["beslutning"]["n"] == 10
    assert out["retest"]["n"] == 4
    assert out["retest"]["earns_keep"] is False


def test_gate_does_not_merge_the_two_samples():
    decision = removal_gate(_losses(8), [{"pnl_usd": 50}] * 4, 8, 4, 1.0)
    assert decision["beslutning"]["n"] == 8
    assert decision["beslutning"]["mean"] < 0
    assert decision["status"] == "beholdt"
    confirmed = removal_gate(_losses(8), _losses(4), 8, 4, 1.0)
    assert confirmed["status"] == "bekraeftet"


def test_confirmed_proposal_does_not_delete_files(tmp_path):
    sentinel = tmp_path / "krypto" / "signal.py"
    sentinel.parent.mkdir(parents=True)
    sentinel.write_text("behold", encoding="utf-8")
    proposal = assess(_losses(14), min_decision=8, min_retest=4, holdout_frac=0.3)
    proposal["kind"] = "strategi"
    proposal["name"] = "dyk"
    report = publish([proposal], tmp_path)
    assert report["sletter_filer"] is False
    assert "sletter aldrig" in report["note"]
    assert sentinel.read_text(encoding="utf-8") == "behold"
    assert (tmp_path / "cleanup_report.json").exists()
    assert (tmp_path / "cleanup_report.md").exists()
