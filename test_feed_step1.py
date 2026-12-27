import os
import tempfile
import numpy as np
import pandas as pd
import paper_store as ps
from feed_builder import build_ranked_candidates, compute_category_stats, FRESH_V1_LABEL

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
        "good_rr": True, "vol_ratio_1h": 2.1, "atr1h_pct": 1.5,
        "rsi_15m": 55.0, "ema20_dist_15m_pct": 0.4, "rsi_15m_slope3": 0.5, "flags": "",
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
                "good_rr": True, "vol_ratio_1h": v1h, "atr1h_pct": 1.6,
                "rsi_15m": 54.0 + idx, "ema20_dist_15m_pct": 0.3 * idx, "rsi_15m_slope3": 0.4, "flags": "",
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
        # Case 4: category_stats uses ONLY order=fresh_v1 rows (legacy feed rows without flag excluded)
        empty_stats = compute_category_stats(pd.DataFrame(), updated_at_iso="2026-12-23T03:00:00+00:00")
        ps.write_category_stats_tab(empty_stats)
        df_stats = ps.load_category_stats(force_refresh=True)
        expected_cols = [
            "category", "btc_tier_group", "n_blocks", "blocks_missing_to_30",
            "n_trades", "avg_t1_r", "avg_t2_r", "avg_ctrl_r", "excess_r",
            "ci_lower", "ci_upper", "positive_weeks_streak", "updated_at"
        ]
        assert list(df_stats.columns) == expected_cols
        assert len(df_stats) == 12
        assert (df_stats["excess_r"] == "evidence insufficient").all()

        mock_trades = pd.DataFrame([
            {
                "source": "CTRL", "btc_tier": "BULLISH", "status": "TP",
                "opened_at": "2026-12-23T01:00:00+00:00", "entry": "100", "sl": "98",
                "fee_pct": "0.2", "t1_pnl_pct": "1.0", "t2_pnl_pct": "1.0", "flags": ""
            },
            {
                "source": "feed", "btc_tier": "BULLISH", "status": "TP",
                "opened_at": "2026-12-23T01:30:00+00:00", "entry": "100", "sl": "98",
                "fee_pct": "0.2", "t1_pnl_pct": "2.2", "t2_pnl_pct": "2.2",
                "flags": "feed_cat_momentum;feed_rank_1"
            },
            {
                "source": "feed", "btc_tier": "BULLISH", "status": "TP",
                "opened_at": "2026-12-23T02:00:00+00:00", "entry": "100", "sl": "98",
                "fee_pct": "0.2", "t1_pnl_pct": "2.2", "t2_pnl_pct": "2.2",
                "flags": "order=fresh_v1;feed_cat_watchlist;feed_rank_1"
            },
        ])
        st_filtered = compute_category_stats(mock_trades, updated_at_iso="2026-12-23T03:00:00+00:00")
        mom_bull = next(x for x in st_filtered if x["category"] == "momentum" and x["btc_tier_group"] == "BULLISH")
        wl_bull = next(x for x in st_filtered if x["category"] == "watchlist" and x["btc_tier_group"] == "BULLISH")
        assert mom_bull["n_trades"] == 0 and wl_bull["n_trades"] == 1
        print("PASS Case 4: category_stats includes only order=fresh_v1 rows and excludes legacy unflagged feed rows.")

        # Case 5: RS wiring on cached 1h candles (rs24 in [+1%, +5%] and rs6 >= +0.5%)
        btc_closes = np.linspace(50000.0, 49200.0, 70)
        btc_1h = _make_1h_df(btc_closes)
        strong_rs_closes = np.linspace(10.0, 10.65, 69)
        weak_rs_closes = np.linspace(10.0, 9.2, 69)
        rs_cands = [
            {
                "symbol": "STRONG_RS", "exchange": "Binance", "entry": 10.65, "sl": 10.45,
                "t1": 10.80, "t2": 10.90, "score": 3, "score_pts": "65 pts",
                "actionable": False, "is_momentum": False, "bearish_smart_ok": True,
                "good_rr": True, "vol_ratio_1h": 2.4, "atr1h_pct": 1.6,
                "rsi_15m": 58.0, "ema20_dist_15m_pct": 0.5, "rsi_15m_slope3": 0.4,
                "flags": "", "h1_closed": _make_1h_df(strong_rs_closes),
            },
            {
                "symbol": "WEAK_RS", "exchange": "Binance", "entry": 9.2, "sl": 9.0,
                "t1": 9.4, "t2": 9.5, "score": 5, "score_pts": "95 pts",
                "actionable": True, "is_momentum": False, "bearish_smart_ok": True,
                "good_rr": True, "vol_ratio_1h": 1.8, "atr1h_pct": 1.6,
                "rsi_15m": 55.0, "ema20_dist_15m_pct": 0.5, "rsi_15m_slope3": 0.4,
                "flags": "", "h1_closed": _make_1h_df(weak_rs_closes),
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
        rs_written_syms = [r["symbol"] for r in r5 if r.get("feed_category") == "rs" and r.get("feed_bucket") == "feed"]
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
            "bearish_smart_ok": True, "good_rr": True, "vol_ratio_1h": 2.8,
            "atr1h_pct": 1.6, "rsi_15m": 65.5, "ema20_dist_15m_pct": 0.4,
            "rsi_15m_slope3": 0.6, "candles_since_rsi65_cross": 1,
            "chg_24h_pct": 4.5, "flags": "",
        }]
        r6, _ = build_ranked_candidates(
            live_results=dup_cand,
            btc_1h_df=None,
            btc_tier="BULLISH",
            watchlist_coins=["UNI"],
            scan_id="Synth-Dedup",
            scan_time_iso="2026-12-23T05:00:00+00:00",
            tickers_override={"UNI": {"price": 4.443, "pct_24h": 4.5}},
            enrich_fn=lambda rd, ex: rd,
        )
        fresh_r6 = [r for r in r6 if r.get("feed_bucket") == "feed"]
        old_r6 = [r for r in r6 if r.get("feed_bucket") == "feed_old"]
        assert len(fresh_r6) == 1 and len(old_r6) == 1
        assert "order=fresh_v1" in fresh_r6[0]["flags"] and "order=old" in old_r6[0]["flags"]
        assert "feed_cat_momentum" in fresh_r6[0]["flags"] and "feed_cat_top_movers" in fresh_r6[0]["flags"]
        assert fresh_r6[0]["sl"] == 4.37635 and fresh_r6[0]["t2"] == 4.54075
        print(f"PASS Case 6: A/B deduplicated rows verified ({FRESH_V1_LABEL}: flags={fresh_r6[0]['flags']}).")

        # Case 7: Synthetic least-extended-first test across EVERY list
        btc_rs = _make_1h_df(np.linspace(50000.0, 49200.0, 70))
        all_lists_cands = [
            {
                "symbol": "MOM_LATE", "exchange": "Binance", "entry": 10.0, "sl": 9.85, "t1": 10.12, "t2": 10.17,
                "score": 4, "score_pts": "80 pts", "actionable": True, "is_momentum": True,
                "rsi_15m": 67.5, "mom_fresh_dist": 2.5, "candles_since_rsi65_cross": 3,
                "ema20_dist_15m_pct": 1.1, "rsi_15m_slope3": 0.2, "atr1h_pct": 1.6,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio": 3.2, "vol_ratio_1h": 3.5, "flags": "",
            },
            {
                "symbol": "MOM_EARLY", "exchange": "Binance", "entry": 10.0, "sl": 9.85, "t1": 10.12, "t2": 10.17,
                "score": 4, "score_pts": "80 pts", "actionable": True, "is_momentum": True,
                "rsi_15m": 65.4, "mom_fresh_dist": 0.4, "candles_since_rsi65_cross": 0,
                "ema20_dist_15m_pct": 0.3, "rsi_15m_slope3": 0.9, "atr1h_pct": 1.6,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio": 2.3, "vol_ratio_1h": 2.2, "flags": "",
            },
            {
                "symbol": "WL_EXT", "exchange": "Binance", "entry": 20.0, "sl": 19.6, "t1": 20.32, "t2": 20.44,
                "score": 5, "score_pts": "95 pts", "actionable": True, "is_momentum": False,
                "rsi_15m": 61.5, "ema20_dist_15m_pct": 1.2, "rsi_15m_slope3": 0.3, "atr1h_pct": 1.6,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio": 1.8, "vol_ratio_1h": 2.0, "flags": "",
            },
            {
                "symbol": "WL_FRESH", "exchange": "Binance", "entry": 20.0, "sl": 19.6, "t1": 20.32, "t2": 20.44,
                "score": 4, "score_pts": "85 pts", "actionable": True, "is_momentum": False,
                "rsi_15m": 54.0, "ema20_dist_15m_pct": 0.2, "rsi_15m_slope3": 0.6, "atr1h_pct": 1.6,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio": 1.6, "vol_ratio_1h": 1.8, "flags": "",
            },
            {
                "symbol": "RS_SLOW6", "exchange": "Binance", "entry": 10.65, "sl": 10.45, "t1": 10.80, "t2": 10.90,
                "score": 3, "score_pts": "65 pts", "actionable": False, "is_momentum": False,
                "rsi_15m": 58.0, "ema20_dist_15m_pct": 0.6, "rsi_15m_slope3": 0.3, "atr1h_pct": 1.6,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio": 1.5, "vol_ratio_1h": 1.8, "flags": "",
                "h1_closed": _make_1h_df(np.concatenate([np.linspace(10.0, 10.58, 63), np.linspace(10.59, 10.65, 6)])),
            },
            {
                "symbol": "RS_FAST6", "exchange": "Binance", "entry": 10.65, "sl": 10.45, "t1": 10.80, "t2": 10.90,
                "score": 3, "score_pts": "65 pts", "actionable": False, "is_momentum": False,
                "rsi_15m": 57.0, "ema20_dist_15m_pct": 0.4, "rsi_15m_slope3": 0.5, "atr1h_pct": 1.6,
                "bearish_smart_ok": True, "good_rr": True, "vol_ratio": 1.7, "vol_ratio_1h": 2.1, "flags": "",
                "h1_closed": _make_1h_df(np.concatenate([np.linspace(10.0, 10.30, 63), np.linspace(10.35, 10.65, 6)])),
            },
            {
                "symbol": "TM_FAR", "exchange": "Binance", "entry": 40.0, "sl": 39.2, "t1": 40.64, "t2": 40.88,
                "score": 4, "score_pts": "80 pts", "actionable": False, "is_momentum": False,
                "rsi_15m": 60.0, "ema20_dist_15m_pct": 1.3, "rsi_15m_slope3": 0.4, "atr1h_pct": 1.6,
                "chg_24h_pct": 6.5, "bearish_smart_ok": True, "good_rr": True, "vol_ratio": 1.8, "vol_ratio_1h": 2.5, "flags": "",
            },
            {
                "symbol": "TM_NEAR", "exchange": "Binance", "entry": 40.0, "sl": 39.2, "t1": 40.64, "t2": 40.88,
                "score": 4, "score_pts": "80 pts", "actionable": False, "is_momentum": False,
                "rsi_15m": 56.0, "ema20_dist_15m_pct": 0.3, "rsi_15m_slope3": 0.5, "atr1h_pct": 1.6,
                "chg_24h_pct": 3.2, "bearish_smart_ok": True, "good_rr": True, "vol_ratio": 1.6, "vol_ratio_1h": 1.9, "flags": "",
            },
        ]
        r7, _ = build_ranked_candidates(
            live_results=all_lists_cands,
            btc_1h_df=btc_rs,
            btc_tier="BULLISH",
            watchlist_coins=[c["symbol"] for c in all_lists_cands],
            scan_id="Synth-AllLists",
            scan_time_iso="2026-12-23T06:00:00+00:00",
            tickers_override={
                "TM_FAR": {"price": 40.0, "pct_24h": 6.5},
                "TM_NEAR": {"price": 40.0, "pct_24h": 3.2},
            },
            enrich_fn=lambda rd, ex: rd,
        )
        fresh_by_cat = {}
        for row in r7:
            if row.get("feed_bucket") == "feed":
                fresh_by_cat.setdefault(row["feed_category"], []).append(row["symbol"])
        assert fresh_by_cat["momentum"] == ["MOM_EARLY", "MOM_LATE"]
        assert fresh_by_cat["watchlist"] == ["WL_FRESH", "WL_EXT"]
        assert fresh_by_cat["rs"] == ["RS_FAST6", "RS_SLOW6"]
        assert fresh_by_cat["top_movers"] == ["TM_NEAR", "TM_FAR"]

        conf_mom = sorted(
            [c for c in all_lists_cands if c.get("is_momentum")],
            key=lambda x: (x["rsi_15m"] > 70.0, abs(x["rsi_15m"] - 65.0), -x["vol_ratio"]),
        )
        bld_mom = sorted(
            [c for c in all_lists_cands if not c.get("is_momentum") and c["rsi_15m"] >= 58.0 and c["rsi_15m_slope3"] >= 0],
            key=lambda x: (x["rsi_15m"], -x["vol_ratio"]),
        )
        assert [c["symbol"] for c in conf_mom] == ["MOM_EARLY", "MOM_LATE"]
        assert [c["symbol"] for c in bld_mom] == ["RS_SLOW6", "TM_FAR", "WL_EXT"]
        print(f"PASS Case 7: All lists least-extended-first verified -> feed={fresh_by_cat}, practice_mom={[c['symbol'] for c in conf_mom]}, building_mom={[c['symbol'] for c in bld_mom]}")

    print("ALL STEP 1 SYNTHETIC TESTS PASSED.")

if __name__ == "__main__":
    run_all_tests()


