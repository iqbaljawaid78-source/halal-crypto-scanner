import os
import tempfile
import pandas as pd
import paper_store as ps
from feed_builder import build_ranked_candidates, compute_category_stats

def run_all_tests():
    # 0. Reproduce and verify the tuple-unpacking fix from workflow line 107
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
    # Failing shape check (treating tuple as list of dicts)
    try:
        _ = [r.get("feed_bucket") for r in res_tuple]
        raise AssertionError("Expected AttributeError when iterating tuple without unpacking")
    except AttributeError as e:
        print(f"REPRODUCED FAILING SHAPE: {type(e).__name__}: {e}")

    # Fixed unpacking check
    ranked_rows, funnel = res_tuple
    top_rows = [r for r in ranked_rows if r.get("feed_bucket") == "feed"]
    assert len(top_rows) == 1 and top_rows[0]["symbol"] == "ETH"
    print(f"FIXED UNPACKING OUTPUT: top_rows={len(top_rows)}, funnel_WATCH={funnel['WATCH']}")

    # Redirect local storage files to a temporary directory for clean offline testing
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

    print("ALL STEP 1 SYNTHETIC TESTS PASSED.")

if __name__ == "__main__":
    run_all_tests()
