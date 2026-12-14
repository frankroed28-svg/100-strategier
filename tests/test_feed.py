import json
from pathlib import Path

from krypto import feed, logger, scanner


def test_event_has_required_fields_and_shadow_tag(data_dir):
    logger.event("SKANNER", "fandt pulje", "til tjek", coin="BONK", mode="shadow", strategy="mellem")
    rows = feed.read_events()
    assert len(rows) == 1
    event = rows[0]
    for key in ("ts", "time", "agent", "coin", "action", "result", "mode"):
        assert key in event
    assert event["mode"] == "shadow"
    assert event["agent"] == "SKANNER"
    assert event["coin"] == "BONK"
    assert feed.is_shadow(event)


def test_log_is_append_only(data_dir):
    logger.event("SIGNAL", "første", "a", coin="A", mode="live")
    logger.event("RUGTJEK", "anden", "b", coin="B", mode="shadow")
    rows = feed.read_events()
    assert [row["action"] for row in rows] == ["første", "anden"]
    assert len(feed.filter_events(rows, agents={"SIGNAL"})) == 1
    assert len(feed.filter_events(rows, mode="shadow")) == 1


def test_events_keep_last_lines(data_dir):
    from krypto import logger
    for i in range(12):
        logger.event("SKANNER", f"n{i}", "x", coin="A")
    assert logger.cap_events(5) == 5
    rows = feed.read_events()
    assert [row["action"] for row in rows] == [f"n{i}" for i in range(7, 12)]


def test_user_agent_is_ascii():
    from krypto.data import _session

    ua = _session.headers["User-Agent"]
    ua.encode("ascii")
    assert "laesning" in ua


def test_summarize_omits_dead_fields():
    pair = {
        "chainId": "solana", "dexId": "raydium", "pairAddress": "p", "url": "https://dexscreener.com/solana/p",
        "baseToken": {"address": "abc", "symbol": "BONK"},
        "quoteToken": {"symbol": "SOL"},
        "priceUsd": "0.01",
        "liquidity": {"usd": 50000},
        "fdv": 100000, "marketCap": 100000,
        "volume": {"m5": 3000, "h1": 10000, "h24": 80000},
        "txns": {"m5": {"buys": 10, "sells": 4}, "h1": {"buys": 40, "sells": 20}, "h24": {"buys": 100, "sells": 80}},
        "priceChange": {"m5": 2, "h1": 5, "h24": 10},
        "pairCreatedAt": 1_700_000_000_000,
        "info": {"socials": [{"url": "https://x.com"}]},
    }
    market = scanner.summarize(pair, [pair])
    assert "spread_pct" not in market
    assert "has_social" not in market
    assert market["symbol"] == "BONK"
    assert market["kind"] == "dex"


def test_dashboard_markup():
    html = Path("docs/index.html").read_text(encoding="utf-8")
    assert "Eksempeldata" in html
    assert "TEST_START" in html or "Testvindue" in html
    assert "SKYGGE" in html
    assert "VAGTEN" in html or "Vagten" in html
    assert "Analytiker" in html
    lowered = html.lower()
    for banned in ("liquidation hunter", "likvidationsring", "ignition", "boligmarked"):
        assert banned not in lowered


def test_dry_ticks_start_and_tag_shadow_shorts(data_dir):
    from bot import tick

    tick(offline=True)
    st = tick(offline=True)
    rows = feed.read_events()
    agents = {row["agent"] for row in rows}
    for name in ("SKANNER", "SIGNAL", "RUGTJEK", "REGIME", "LÆRING", "VAGTEN", "STØRRELSE", "UDFØRELSE", "RISIKOVAGT", "OPRYDNING", "KAPITAL"):
        assert name in agents
    blob = json.dumps(rows, ensure_ascii=False)
    assert "PAPIR-SHORT" in blob
    shorts = [row for row in rows if "PAPIR-SHORT" in row.get("action", "") or "PAPIR-SHORT" in row.get("result", "")]
    assert shorts
    assert all(row["mode"] == "shadow" for row in shorts)
    assert any(row["agent"] == "VAGTEN" and row["action"] == "block" for row in rows)
    assert any("Frank" in (row.get("reason") or row.get("result") or "") for row in rows)
    assert "bnb" not in (st.get("regime") or {})
    assert "median_m5" not in (st.get("regime") or {})
    pm = st["accounts"]["polymarket"]
    assert pm["positions"] == []
    assert pm["cash"] == 0
    assert any(p.get("paper_short") for p in st["accounts"]["mellem"]["positions"] + st["accounts"]["trend"]["positions"])
