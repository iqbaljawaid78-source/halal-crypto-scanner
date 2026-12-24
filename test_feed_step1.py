import os
import tempfile
import numpy as np
import pandas as pd
import paper_store as ps
from feed_builder import build_ranked_candidates, compute_category_stats

def _make_1h_df(closes, volumes=None, start_ms=1798000000000):
    n = len(closes)
    if volumes is None:
        volumes = [1000.0] * n
    rows = []
    for i in range(n):
        c = float(closes[i])
        o = float(closes[i - 1]) if i > 0 else c
        h = max(o, c) * 1.002
        l = min(o, c) * 0.998
        rows.append({
            "open_time": start_ms + i * 3600000,
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": float(volumes[i]),
            "q_vol": float(volumes[i]) * c,
        })
    return pd.DataFrame(rows)

def run_all_tests():
    # 0. Reproduce and verify the tuple-unpacking fix
    sample_sig = {
        "symbol": "ETH", "exchange": "Binance", "entry": 3000.0, "sl": 2940.0,
        "t1": 3048.0, "t2": 3066.0, "score": 5, "score_pts": "92",
        "actionable": True, "is_momentum": False, "bearish_smart_ok": True,
        "good_rr": True, "vol_ratio_1h": 2.1, "flags": "",
    }
    res_tuple = build_ranked_candidates(
        live_results=[sample_sig],
        btc_1h_df=None,
        btc_tier="BULLISH",
        watchlist_coins=["ETH"],
        scan_id="Test-1",
        scan_time_iso="2026-12-23T00:00:00+00:00",
        tickers_override={},
    )
    try:
        _ = [r.get("feed_bucket") for r in res_tuple]
        raise AssertionError("Expected AttributeError when iterating tuple without unpacking")
    except AttributeError as e:
        print(f"REPRODUCED FAILING SHAPE: {type(e).__name__}: {e}")

    ranked_rows, funnel = res_tuple
    top_rows = [r for r in ranked_rows if r.get("feed_bucket") == "feed"]
    assert len(top_rows) == 1 and top_rows[0]["symbol"] == "ETH"
    print(f"FIXED UNPACKING OUTPUT: top_rows={len(top_rows)}, funnel_WATCH={funnel['WATCH']}")

    with tempfile.TemporaryDirectory() as tmpdir:
        ps.LATEST_FEED_FILE = os.path.join(tmpdir, "latest_feed.csv")
        ps.CAT_STATS_FILE = os.path.join(tmpdir, "category_stats.csv")
        ps.get_storage_status = lambda: (False, "Local test mode")

        # Case 1: Synthetic candidates written with exact columns and ranks
        cands = []
        for idx, (sym, v1h) in enumerate([("SOL", 3.2), ("AVAX", 2.5), ("NEAR", 1.9), ("LINK", 1.4)], start=1):
            cands.append({
                "symbol": sym, "exchange": "Binance", "entry": 100.0 + idx,
                "sl": 98.0, "t1": 103.0, "t2": 105.0, "score": 5, "score_pts": "90",
                "actionable": True, "is_momentum": False, "bearish_smart_ok": True,
                "good_rr": True, "vol_ratio_1h": v1h, "flags": "",
            })
        r1, f1 = build_ranked_candidates(
            live_results=cands,
            btc_1h_df=None,
            btc_tier="BULLISH",
            watchlist_coins=["SOL", "AVAX", "NEAR", "LINK"],
            scan_id="Synth-1",
            scan_time_iso="2026-12-23T01:00:00+00:00",
            tickers_override={},
        )
        feed_to_write = [
            {
                "category": r["feed_category"], "coin": r["symbol"], "exchange": "Binance",
                "scan_id": "Synth-1", "scan_time": "2026-12-23T01:00:00+00:00",
                "entry": r["entry"], "sl": r["sl"], "t1": r["t1"], "t2": r["t2"],
                "btc_tier": "BULLISH", "rank": r["feed_rank"], "flags": r["flags"],
            }
            for r in r1 if r.get("feed_bucket") == "feed"
        ]
        ps.write_latest_feed_tab(feed_to_write)
        df_written = ps.load_latest_feed(force_refresh=True)
        assert list(df_written.columns) == ps.LATEST_FEED_COLS
        assert len(df_written) == 3
        assert df_written["coin"].tolist() == ["SOL", "AVAX", "NEAR"]
        assert df_written["rank"].astype(str).tolist() == ["1", "2", "3"]
        print(f"PASS Case 1: Synthetic candidates written ({len(df_written)} rows, coins={df_written['coin'].tolist()}, ranks={df_written['rank'].tolist()}).")

        # Case 2: Empty feed writes 0 rows and clears previous rows
        r2, f2 = build_ranked_candidates(
            live_results=[],
            btc_1h_df=None,
            btc_tier="BULLISH",
            watchlist_coins=["SOL"],
            scan_id="Synth-2",
            scan_time_iso="2026-12-23T02:00:00+00:00",
            tickers_override={},
        )
        assert r2 == []
        ps.write_latest_feed_tab([])
        df_cleared = ps.load_latest_feed(force_refresh=True)
        assert len(df_cleared) == 0
        print("PASS Case 2: Empty feed wrote 0 rows and cleared previous rows.")
        # Case 3: TIER3_CRASH writes 0 rows even with strong candidates
        ps.write_latest_feed_tab(feed_to_write)
        r3, f3 = build_ranked_candidates(
            live_results=cands,
            btc_1h_df=None,
            btc_tier="TIER3_CRASH",
            watchlist_coins=["SOL", "AVAX"],
            scan_id="Synth-3",
            scan_time_iso="2026-12-23T03:00:00+00:00",
            tickers_override={},
        )
        assert r3 == []
        ps.write_latest_feed_tab([])
        df_t3 = ps.load_latest_feed(force_refresh=True)
        assert len(df_t3) == 0
        print("PASS Case 3: TIER3_CRASH produced 0 rows and cleared stale entries.")

        # Case 4: category_stats columns and 'evidence insufficient' on empty data
        stats_rows = compute_category_stats(pd.DataFrame(), updated_at_iso="2026-12-23T03:00:00+00:00")
        ps.write_category_stats_tab(stats_rows)
        df_stats = ps.load_category_stats(force_refresh=True)
        expected_cols = [
            "category", "btc_tier_group", "n_blocks", "blocks_missing_to_30",
            "n_trades", "avg_t1_r", "avg_t2_r", "avg_ctrl_r", "excess_r",
            "ci_lower", "ci_upper", "positive_weeks_streak", "updated_at"
        ]
        assert list(df_stats.columns) == expected_cols
        assert len(df_stats) == 12
        assert (df_stats["excess_r"] == "evidence insufficient").all()
        assert (df_stats["avg_t1_r"] == "evidence insufficient").all()
        print("PASS Case 4: category_stats has exact 13 columns and empty rows show 'evidence insufficient' (not zeros).")

        # Case 5: RS wiring on cached 1h candles (only RS >= 4/5 passes, no extra API calls)
        btc_closes = np.linspace(50000.0, 48500.0, 70)
        btc_1h = _make_1h_df(btc_closes)
        strong_rs_closes = np.linspace(10.0, 11.5, 69)
        weak_rs_closes = np.linspace(10.0, 9.2, 69)
        rs_cands = [
            {
                "symbol": "STRONG_RS", "exchange": "Binance", "entry": 11.5, "sl": 11.2,
                "t1": 11.7, "t2": 11.8, "score": 3, "score_pts": "65 pts",
                "actionable": False, "is_momentum": False, "bearish_smart_ok": True,
                "good_rr": True, "vol_ratio_1h": 2.4, "flags": "",
                "h1_closed": _make_1h_df(strong_rs_closes),
            },
            {
                "symbol": "WEAK_RS", "exchange": "Binance", "entry": 9.2, "sl": 9.0,
                "t1": 9.4, "t2": 9.5, "score": 5, "score_pts": "95 pts",
                "actionable": True, "is_momentum": False, "bearish_smart_ok": True,
                "good_rr": True, "vol_ratio_1h": 1.8, "flags": "",
                "h1_closed": _make_1h_df(weak_rs_closes),
            },
        ]
        r5, f5 = build_ranked_candidates(
            live_results=rs_cands,
            btc_1h_df=btc_1h,
            btc_tier="TIER1_MILD",
            watchlist_coins=["STRONG_RS", "WEAK_RS"],
            scan_id="Synth-RS",
            scan_time_iso="2026-12-23T04:00:00+00:00",
            tickers_override={},
        )
        rs_written_syms = [r["symbol"] for r in r5 if r.get("feed_category") == "rs"]
        assert f5["RS"]["eligible"] == 2
        assert f5["RS"]["passed"] == 1
        assert rs_written_syms == ["STRONG_RS"]
        print(f"PASS Case 5: RS wired on 1h candles (eligible={f5['RS']['eligible']}, passed={f5['RS']['passed']}, written={rs_written_syms}).")

        # Case 6: Cross-category coin deduplication & significant-digit price rounding
        dup_cand = [{
            "symbol": "UNI", "exchange": "Binance",
            "entry": 4.4430000001, "sl": 4.376354999999999,
            "t1": 4.514088000001, "t2": 4.5407459999999995,
            "score": 5, "score_pts": "95 pts",
            "actionable": True, "is_momentum": True, "mom_fresh_dist": 0.5,
            "bearish_smart_ok": True, "good_rr": True, "vol_ratio_1h": 2.8, "flags": "",
        }]
        r6, _ = build_ranked_candidates(
            live_results=dup_cand,
            btc_1h_df=None,
            btc_tier="BULLISH",
            watchlist_coins=["UNI"],
            scan_id="Synth-Dedup",
            scan_time_iso="2026-12-23T05:00:00+00:00",
            tickers_override={"UNI": {"price": 4.443, "pct_24h": 8.5}},
            enrich_fn=lambda rd, ex: rd,
        )
        assert len(r6) == 1
        assert "feed_cat_momentum" in r6[0]["flags"] and "feed_cat_top_movers" in r6[0]["flags"]
        assert r6[0]["sl"] == 4.37635 and r6[0]["t2"] == 4.54075
        print(f"PASS Case 6: Multi-category coin deduplicated (rows={len(r6)}, flags={r6[0]['flags']}, sl={r6[0]['sl']}, t2={r6[0]['t2']}).")

        # Case 7: Synthetic ordering assertions across all 4 feed categories (current v1 order)
        btc_up = _make_1h_df(np.linspace(50000.0, 49000.0, 70))
        all_cat_cands = [
            {
                "symbol": "MOM_HOT", "exchange": "Binance", "entry": 10.0, "sl": 9.85, "t1": 10.12, "t2": 10.17,
                "score": 4, "score_pts": "80 pts", "actionable": True, "is_momentum": True,
                "rsi_15m": 70.8, "mom_fresh_dist": 5.8, "bearish_smart_ok": True, "good_rr": True, "vol_ratio_1h": 3.5, "flags": "",
            },
            {
                "symbol": "MOM_FRESH", "exchange": "Binance", "entry": 10.0, "sl": 9.85, "t1": 10.12, "t2": 10.17,
                "score": 4, "score_pts": "80 pts", "actionable": True, "is_momentum": True,
                "rsi_15m": 65.4, "mom_fresh_dist": 0.4, "bearish_smart_ok": True, "good_rr": True, "vol_ratio_1h": 2.1, "flags": "",
            },
            {
                "symbol": "WL_4", "exchange": "Binance", "entry": 20.0, "sl": 19.6, "t1": 20.32, "t2": 20.44,
                "score": 4, "score_pts": "85 pts", "actionable": True, "is_momentum": False,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio_1h": 3.0, "flags": "",
            },
            {
                "symbol": "WL_5", "exchange": "Binance", "entry": 20.0, "sl": 19.6, "t1": 20.32, "t2": 20.44,
                "score": 5, "score_pts": "95 pts", "actionable": True, "is_momentum": False,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio_1h": 1.6, "flags": "",
            },
            {
                "symbol": "RS_MOD", "exchange": "Binance", "entry": 30.0, "sl": 29.4, "t1": 30.48, "t2": 30.66,
                "score": 3, "score_pts": "65 pts", "actionable": False, "is_momentum": False,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio_1h": 1.5, "flags": "",
                "h1_closed": _make_1h_df(np.linspace(10.0, 10.6, 69)),
            },
            {
                "symbol": "RS_HIGH", "exchange": "Binance", "entry": 30.0, "sl": 29.4, "t1": 30.48, "t2": 30.66,
                "score": 3, "score_pts": "65 pts", "actionable": False, "is_momentum": False,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio_1h": 2.5, "flags": "",
                "h1_closed": _make_1h_df(np.linspace(10.0, 11.8, 69)),
            },
            {
                "symbol": "TM_VOL1", "exchange": "Binance", "entry": 40.0, "sl": 39.2, "t1": 40.64, "t2": 40.88,
                "score": 4, "score_pts": "80 pts", "actionable": True, "is_momentum": False,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio_1h": 1.4, "adx_1h": 24.0, "flags": "",
            },
            {
                "symbol": "TM_VOL2", "exchange": "Binance", "entry": 40.0, "sl": 39.2, "t1": 40.64, "t2": 40.88,
                "score": 4, "score_pts": "80 pts", "actionable": True, "is_momentum": False,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio_1h": 2.9, "adx_1h": 28.0, "flags": "",
            },
        ]
        r7, _ = build_ranked_candidates(
            live_results=all_cat_cands,
            btc_1h_df=btc_up,
            btc_tier="BULLISH",
            watchlist_coins=["MOM_HOT", "MOM_FRESH", "WL_4", "WL_5", "RS_MOD", "RS_HIGH", "TM_VOL1", "TM_VOL2"],
            scan_id="Synth-Order",
            scan_time_iso="2026-12-23T06:00:00+00:00",
            tickers_override={
                "TM_VOL1": {"price": 40.0, "pct_24h": 12.0},
                "TM_VOL2": {"price": 40.0, "pct_24h": 6.0},
            },
            enrich_fn=lambda rd, ex: rd,
        )
        by_cat = {}
        for row in r7:
            by_cat.setdefault(row["feed_category"], []).append(row["symbol"])
        assert by_cat["momentum"] == ["MOM_FRESH", "MOM_HOT"]
        assert by_cat["watchlist"] == ["WL_5", "WL_4"]
        assert by_cat["rs"] == ["RS_HIGH", "RS_MOD"]
        assert by_cat["top_movers"] == ["TM_VOL2", "TM_VOL1"]
        print(f"PASS Case 7: Feed category order verified -> {by_cat}")

    print("ALL STEP 1 SYNTHETIC TESTS PASSED.")

if __name__ == "__main__":
    run_all_tests()
