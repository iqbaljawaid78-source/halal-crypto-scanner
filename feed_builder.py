import math
import requests
from collections import Counter
from datetime import datetime, timezone
import pandas as pd
import numpy as np
import relative_strength as rs
from market_health import normalize_1h
from cache_shim import cache_data
from concurrent.futures import ThreadPoolExecutor, as_completed

_fb_session = requests.Session()
_fb_session.headers.update({"User-Agent": "Mozilla/5.0"})

FRESH_V1_LABEL = "ترتیب: تازگی (تجرباتی)"

FRESH_V1_CONFIG = {
    "ATR1H_MIN": 1.2,
    "RSI15_MAX": 68.0,
    "EMA20_DIST_15M_MAX": 1.5,
    "RSI15_SLOPE3_MIN": 0.0,
    "MOM_CROSS_CANDLES_MAX": 3,
    "WL_RSI15_IDEAL_LOW": 52.0,
    "WL_RSI15_IDEAL_HIGH": 62.0,
    "RS24_MIN": 1.0,
    "RS24_MAX": 5.0,
    "RS6_MIN": 0.5,
    "TM_CHG24_MIN": 1.5,
    "TM_CHG24_MAX": 8.0,
}

@cache_data(ttl=120)
def _fetch_24h_tickers_headless(exchange_name):
    if exchange_name == "Binance":
        u = "https://data-api." + "binance.vision" + "/api/v3/ticker/24hr"
        try:
            r = _fb_session.get(u, timeout=6)
            if r.status_code == 200:
                out = {}
                for item in r.json():
                    sym = str(item.get("symbol", ""))
                    if sym.endswith("USDT"):
                        base = sym[:-4]
                        try:
                            out[base] = {
                                "price": float(item.get("lastPrice", 0)),
                                "pct_24h": float(item.get("priceChangePercent", 0)),
                                "q_vol": float(item.get("quoteVolume", 0)),
                            }
                        except (ValueError, TypeError):
                            pass
                return out
        except Exception:
            return {}
    elif exchange_name == "KuCoin":
        u = "https://api." + "kucoin" + ".com/api/v1/market/allTickers"
        try:
            r = _fb_session.get(u, timeout=6)
            if r.status_code == 200:
                tickers = r.json().get("data", {}).get("ticker", [])
                out = {}
                for t in tickers:
                    sym = str(t.get("symbol", ""))
                    if sym.endswith("-USDT"):
                        base = sym[:-5]
                        try:
                            out[base] = {
                                "price": float(t.get("last", 0)),
                                "pct_24h": float(t.get("changeRate", 0)) * 100.0,
                                "q_vol": float(t.get("volValue", 0)),
                            }
                        except (ValueError, TypeError):
                            pass
                return out
        except Exception:
            return {}
    elif exchange_name == "MEXC":
        u = "https://api." + "mexc" + ".com/api/v3/ticker/24hr"
        try:
            r = _fb_session.get(u, timeout=6)
            if r.status_code == 200:
                out = {}
                for item in r.json():
                    sym = str(item.get("symbol", ""))
                    if sym.endswith("USDT"):
                        base = sym[:-4]
                        try:
                            out[base] = {
                                "price": float(item.get("lastPrice", 0)),
                                "pct_24h": float(item.get("priceChangePercent", 0)),
                                "q_vol": float(item.get("quoteVolume", 0)),
                            }
                        except (ValueError, TypeError):
                            pass
                return out
        except Exception:
            return {}
    return {}
def _enrich_mover_headless(row_dict, exchange_name="Binance"):
    try:
        import movers_enrich as _me
        fn = getattr(_me, "enrich", getattr(_me, "enrich_movers", getattr(_me, "enrich_top_movers", None)))
        if callable(fn):
            try:
                return fn(row_dict, exchange_name)
            except TypeError:
                return fn(row_dict)
    except Exception:
        pass
    return row_dict

FEED_RANK_CONFIG = {
    "DATA_REORDER_ENABLED": False,
    "MIN_SAMPLE_N": 30,
    "MIN_POSITIVE_WEEKS": 2,
    "HYSTERESIS_RUNS": 2,
    "TOP_COINS_MIN": 3,
    "TOP_COINS_MAX": 5,
    "LOG_TOP_PER_CAT": 3,
    "LOG_REST_START": 4,
    "LOG_REST_END": 6,
    "DRIFT_MAX_PCT": 0.30,
    "STALE_MINUTES": 90,
}

CATEGORY_LABELS = {
    "momentum": "⚡ Momentum (MOM / MOM2)",
    "watchlist": "📋 Watchlist Setups (4/5–5/5)",
    "rs": "🧭 BTC-Independent (RS)",
    "top_movers": "🚀 Top Movers (Clean)",
}

TIER_GROUPS = ["BULLISH", "TIER1_MILD", "TIER2_SEVERE"]

_T_CRIT_95 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
    11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
    26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
    40: 2.021, 60: 2.000, 80: 1.990, 100: 1.984, 120: 1.980,
}

def t_critical_95(df):
    if df <= 0:
        return 1.960
    if df in _T_CRIT_95:
        return _T_CRIT_95[df]
    if df > 120:
        return 1.960
    keys = sorted(_T_CRIT_95.keys())
    lower_k = max(k for k in keys if k < df)
    upper_k = min(k for k in keys if k > df)
    frac = (df - lower_k) / float(upper_k - lower_k)
    return round(_T_CRIT_95[lower_k] + frac * (_T_CRIT_95[upper_k] - _T_CRIT_95[lower_k]), 4)

def get_category_order(btc_tier):
    t = str(btc_tier or "").strip().upper()
    if t == "TIER3_CRASH":
        return []
    if t == "BULLISH":
        return ["momentum", "watchlist", "rs", "top_movers"]
    return ["rs", "watchlist", "momentum", "top_movers"]

def _fval(val, default=0.0):
    try:
        if val is None or str(val).strip() == "":
            return default
        return float(val)
    except Exception:
        return default

def round_sig_price(val, sig=6):
    try:
        v = float(val)
        if v == 0.0 or math.isnan(v) or math.isinf(v):
            return v
        return float(f"{v:.{sig}g}")
    except Exception:
        return val
def _prep_1h_frame(df1h):
    if df1h is None or df1h.empty:
        return None
    d = df1h.copy()
    if not isinstance(d.index, pd.DatetimeIndex):
        if "open_time" in d.columns:
            ts = pd.to_numeric(d["open_time"], errors="coerce")
            unit = "ms" if ts.dropna().median() > 1e11 else "s"
            d.index = pd.to_datetime(ts, unit=unit, utc=True)
        else:
            d.index = pd.to_datetime(d.index, utc=True)
    elif d.index.tz is None:
        d.index = d.index.tz_localize("UTC")
    else:
        d.index = d.index.tz_convert("UTC")
    d = d[~d.index.duplicated(keep="last")].sort_index()
    return normalize_1h(d)

def _fresh_base_fail_reason(r):
    cfg = FRESH_V1_CONFIG
    if _fval(r.get("atr1h_pct"), 0.0) < cfg["ATR1H_MIN"]:
        return "atr1h<1.2"
    if _fval(r.get("rsi_15m"), 99.0) > cfg["RSI15_MAX"]:
        return "rsi15>68"
    if _fval(r.get("ema20_dist_15m_pct"), 99.0) > cfg["EMA20_DIST_15M_MAX"]:
        return "ema20_dist>1.5"
    if _fval(r.get("rsi_15m_slope3"), -99.0) < cfg["RSI15_SLOPE3_MIN"]:
        return "rsi_slope3<0"
    return ""

def _wl_rsi_rank(x):
    cfg = FRESH_V1_CONFIG
    r15 = _fval(x.get("rsi_15m"), 99.0)
    in_band = (cfg["WL_RSI15_IDEAL_LOW"] <= r15 <= cfg["WL_RSI15_IDEAL_HIGH"])
    return (0 if in_band else 1, r15 if in_band else abs(r15 - 57.0))

def _sort_fresh_momentum(items):
    return sorted(items, key=lambda x: (
        int(_fval(x.get("candles_since_rsi65_cross"), 999)),
        _fval(x.get("ema20_dist_15m_pct"), 999.0),
        -_fval(x.get("vol_ratio_1h"), 0.0),
    ))

def _sort_fresh_watchlist(items):
    return sorted(items, key=lambda x: (
        _fval(x.get("ema20_dist_15m_pct"), 999.0),
        _wl_rsi_rank(x),
        -_fval(str(x.get("score_pts", "0")).replace("pts", "").strip(), 0.0),
    ))

def _sort_fresh_rs(items):
    return sorted(items, key=lambda x: -_fval(x.get("rs_6h_pct"), 0.0))

def _sort_fresh_top_movers(items):
    return sorted(items, key=lambda x: (
        _fval(x.get("ema20_dist_15m_pct"), 999.0),
        -_fval(x.get("vol_ratio_1h"), 0.0),
    ))

def _rank_pools_fresh_order_only(mom_pool, wl_pool, rs_pool, tm_pool):
    return {
        "momentum": _sort_fresh_momentum(mom_pool),
        "watchlist": _sort_fresh_watchlist(wl_pool),
        "rs": _sort_fresh_rs(rs_pool),
        "top_movers": _sort_fresh_top_movers(tm_pool),
    }

def _rank_pools_fresh_v1(mom_pool, wl_pool, rs_pool, tm_pool):
    cfg = FRESH_V1_CONFIG
    drop_reasons = {"MOM": Counter(), "WATCH": Counter(), "RS": Counter(), "TOP": Counter()}

    f_mom = []
    for r in mom_pool:
        br = _fresh_base_fail_reason(r)
        if br:
            drop_reasons["MOM"][br] += 1
            continue
        if int(_fval(r.get("candles_since_rsi65_cross"), 999)) > cfg["MOM_CROSS_CANDLES_MAX"]:
            drop_reasons["MOM"]["cross_candles>3"] += 1
            continue
        f_mom.append(r)

    f_wl = []
    for r in wl_pool:
        br = _fresh_base_fail_reason(r)
        if br:
            drop_reasons["WATCH"][br] += 1
            continue
        f_wl.append(r)

    f_rs = []
    for r in rs_pool:
        br = _fresh_base_fail_reason(r)
        if br:
            drop_reasons["RS"][br] += 1
            continue
        rs24 = _fval(r.get("rs_excess_pct"), 0.0)
        if not (cfg["RS24_MIN"] <= rs24 <= cfg["RS24_MAX"]):
            drop_reasons["RS"]["rs24_out_of_1_5"] += 1
            continue
        if _fval(r.get("rs_6h_pct"), 0.0) < cfg["RS6_MIN"]:
            drop_reasons["RS"]["rs6<0.5"] += 1
            continue
        f_rs.append(r)

    f_tm = []
    for r in tm_pool:
        br = _fresh_base_fail_reason(r)
        if br:
            drop_reasons["TOP"][br] += 1
            continue
        chg = _fval(r.get("chg_24h_pct", r.get("pct_24h")), 0.0)
        if not (cfg["TM_CHG24_MIN"] <= chg <= cfg["TM_CHG24_MAX"]):
            drop_reasons["TOP"]["chg24_out_of_1.5_8"] += 1
            continue
        fl = str(r.get("flags", "")).lower()
        if any(bad in fl for bad in ("extended", "spike-fade")):
            drop_reasons["TOP"]["extended_or_fade"] += 1
            continue
        f_tm.append(r)

    return {
        "momentum": _sort_fresh_momentum(f_mom),
        "watchlist": _sort_fresh_watchlist(f_wl),
        "rs": _sort_fresh_rs(f_rs),
        "top_movers": _sort_fresh_top_movers(f_tm),
    }, drop_reasons

def _collect_order_rows(pools, cat_order, order_tag, bucket_top_name, bucket_rest_name, scan_id, scan_time_iso, tier_u):
    out_rows = []
    seen_by_sym = {}
    written_by_cat = {c: 0 for c in cat_order}
    dup_by_cat = {c: 0 for c in cat_order}
    for cat in cat_order:
        items = pools.get(cat, [])[: FEED_RANK_CONFIG["LOG_REST_END"]]
        for rank_idx, item in enumerate(items, start=1):
            is_top = rank_idx <= FEED_RANK_CONFIG["LOG_TOP_PER_CAT"]
            feed_flag = f"feed_cat_{cat};feed_rank_{rank_idx}"
            sym_u = str(item.get("symbol", "")).strip().upper()
            if sym_u in seen_by_sym:
                existing_row = seen_by_sym[sym_u]
                prev_flags = str(existing_row.get("flags", "")).strip()
                existing_row["flags"] = f"{prev_flags};{feed_flag}" if prev_flags else feed_flag
                if is_top:
                    dup_by_cat[cat] += 1
                if is_top and existing_row.get("feed_bucket") != bucket_top_name:
                    existing_row["feed_bucket"] = bucket_top_name
                    written_by_cat[cat] += 1
                continue

            if is_top:
                written_by_cat[cat] += 1
            base_flags = str(item.get("flags", "")).strip()
            order_flag = f"order={order_tag}"
            parts = [p for p in (base_flags, order_flag, feed_flag) if p]
            row_copy = dict(item)
            for p_col in ("entry", "sl", "t1", "t2", "tp1", "tp2", "price"):
                if p_col in row_copy and row_copy[p_col] not in ("", None):
                    row_copy[p_col] = round_sig_price(row_copy[p_col], sig=6)
            row_copy["feed_category"] = cat
            row_copy["feed_rank"] = rank_idx
            row_copy["feed_bucket"] = bucket_top_name if is_top else bucket_rest_name
            row_copy["order_mode"] = order_tag
            row_copy["flags"] = ";".join(parts)
            row_copy["scan_id"] = scan_id
            row_copy["scan_time"] = scan_time_iso
            row_copy["btc_tier"] = tier_u
            out_rows.append(row_copy)
            seen_by_sym[sym_u] = row_copy
    return out_rows, written_by_cat, dup_by_cat

def build_ranked_candidates(
    live_results,
    btc_1h_df,
    btc_tier,
    exchange="Binance",
    watchlist_coins=None,
    t1_net=0.014,
    t2_net=0.02,
    fee_pct=0.2,
    scan_id="",
    scan_time_iso="",
    tickers_override=None,
    enrich_fn=None,
):
    tier_u = str(btc_tier or "").strip().upper()
    blockers = Counter()
    funnel = {
        "MOM": {"eligible": 0, "passed": 0, "written": 0, "drop_reasons": {}},
        "WATCH": {"eligible": 0, "passed": 0, "written": 0, "drop_reasons": {}},
        "RS": {"eligible": 0, "passed": 0, "written": 0, "drop_reasons": {}},
        "TOP": {"eligible": 0, "passed": 0, "written": 0, "drop_reasons": {}},
        "top_blocker": "none (0 removed)",
    }
    if tier_u == "TIER3_CRASH" or not live_results:
        if tier_u == "TIER3_CRASH":
            funnel["top_blocker"] = f"btc_tier3_crash (removed {len(live_results or [])} candidates)"
        return [], funnel

    sig_map = {str(r.get("symbol", "")).upper(): r for r in live_results}

    mom_eligible = [r for r in live_results if r.get("is_momentum")]
    funnel["MOM"]["eligible"] = len(mom_eligible)
    mom_pool = []
    for r in mom_eligible:
        if tier_u != "BULLISH" and not r.get("bearish_smart_ok"):
            blockers["bearish_smart_filter"] += 1
            continue
        mom_pool.append(r)
    funnel["MOM"]["passed"] = len(mom_pool)
    mom_pool.sort(
        key=lambda x: (-_fval(x.get("mom_fresh_dist"), 999.0), _fval(x.get("vol_ratio_1h"), 0.0)),
        reverse=True,
    )

    watch_eligible = [r for r in live_results if not r.get("is_momentum")]
    funnel["WATCH"]["eligible"] = len(watch_eligible)
    wl_pool = []
    for r in watch_eligible:
        if int(r.get("score", 0)) < 4:
            blockers["score<4"] += 1
            continue
        if tier_u == "BULLISH":
            if not r.get("actionable"):
                for br in str(r.get("filter_reason", "not_actionable")).split(";"):
                    if br and br != "passed":
                        blockers[br] += 1
                continue
        else:
            if not r.get("bearish_smart_ok"):
                blockers["bearish_smart_filter"] += 1
                continue
            if not r.get("good_rr"):
                blockers["weak_rr"] += 1
                continue
        wl_pool.append(r)
    funnel["WATCH"]["passed"] = len(wl_pool)
    wl_pool.sort(
        key=lambda x: (int(x.get("score", 0)), _fval(x.get("vol_ratio_1h"), 0.0)),
        reverse=True,
    )

    rs_pool = []
    if btc_1h_df is not None and len(btc_1h_df) >= 61:
        btc_closed = _prep_1h_frame(btc_1h_df.iloc[:-1])
        coin_frames = {}
        for r in live_results:
            h1_raw = r.get("h1_closed")
            if h1_raw is not None and len(h1_raw) >= 60:
                norm_c = _prep_1h_frame(h1_raw)
                if norm_c is not None and len(norm_c) >= 60:
                    coin_frames[r["symbol"]] = norm_c
        rs_raw = rs.scan(coin_frames, btc_closed)
        funnel["RS"]["eligible"] = len(rs_raw)
        for item in rs_raw:
            sym = str(item.get("symbol", "")).upper()
            base_sig = sig_map.get(sym)
            if not base_sig:
                continue
            if int(item.get("score", 0)) < 4:
                blockers["rs_score<4"] += 1
                continue
            if tier_u != "BULLISH" and not base_sig.get("bearish_smart_ok"):
                blockers["bearish_smart_filter"] += 1
                continue
            merged = dict(base_sig)
            merged["rs_score"] = int(item.get("score", 0))
            merged["rs_excess_pct"] = _fval(item.get("rs24"), 0.0)
            merged["rs_6h_pct"] = _fval(item.get("rs6"), 0.0)
            rs_pool.append(merged)
    funnel["RS"]["passed"] = len(rs_pool)
    rs_pool.sort(
        key=lambda x: (int(x.get("rs_score", 0)), _fval(x.get("rs_excess_pct"), 0.0), _fval(x.get("vol_ratio_1h"), 0.0)),
        reverse=True,
    )

    tm_pool = []
    tickers = tickers_override if tickers_override is not None else _fetch_24h_tickers_headless(exchange)
    do_enrich = enrich_fn if callable(enrich_fn) else _enrich_mover_headless
    if tickers and watchlist_coins:
        cand_rows = []
        for c in watchlist_coins:
            sym = str(c).strip().upper()
            tk = tickers.get(sym)
            base_sig = sig_map.get(sym)
            if not tk or not base_sig or float(tk.get("pct_24h", 0)) <= 0:
                continue
            funnel["TOP"]["eligible"] += 1
            if int(base_sig.get("score", 0)) < 4:
                blockers["score<4"] += 1
                continue
            if tier_u != "BULLISH" and not base_sig.get("bearish_smart_ok"):
                blockers["bearish_smart_filter"] += 1
                continue
            rd = dict(base_sig)
            rd["price"] = tk["price"]
            rd["pct_24h"] = tk["pct_24h"]
            cand_rows.append(rd)
        cand_rows.sort(key=lambda x: _fval(x.get("pct_24h"), 0.0), reverse=True)
        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = [ex.submit(do_enrich, rd, exchange) for rd in cand_rows[:12]]
            for f in as_completed(futs):
                enr = f.result()
                fl = str(enr.get("flags", "")).lower()
                if any(bad in fl for bad in ("extended", "spike-fade", "thin")):
                    blockers["top_mover_flag_extended_or_fade"] += 1
                    continue
                tm_pool.append(enr)
    funnel["TOP"]["passed"] = len(tm_pool)
    tm_pool.sort(
        key=lambda x: (_fval(x.get("vol_ratio_1h"), 0.0), _fval(x.get("adx_1h"), 0.0)),
        reverse=True,
    )


    old_pools = {
        "momentum": mom_pool,
        "watchlist": wl_pool,
        "rs": rs_pool,
        "top_movers": tm_pool,
    }
    order_only_pools = _rank_pools_fresh_order_only(mom_pool, wl_pool, rs_pool, tm_pool)
    fresh_pools, drop_reasons = _rank_pools_fresh_v1(mom_pool, wl_pool, rs_pool, tm_pool)
    cat_to_key = {"momentum": "MOM", "watchlist": "WATCH", "rs": "RS", "top_movers": "TOP"}
    cat_order = get_category_order(tier_u)

    fresh_rows, fresh_written, fresh_dups = _collect_order_rows(
        fresh_pools, cat_order, "fresh_v1", "feed", "feed_rest", scan_id, scan_time_iso, tier_u
    )
    order_only_rows, _, _ = _collect_order_rows(
        order_only_pools, cat_order, "fresh_order_only", "feed_order", "feed_order_rest", scan_id, scan_time_iso, tier_u
    )
    old_rows, _, _ = _collect_order_rows(
        old_pools, cat_order, "old", "feed_old", "feed_old_rest", scan_id, scan_time_iso, tier_u
    )

    for cat in cat_order:
        k = cat_to_key[cat]
        funnel[k]["written"] = fresh_written.get(cat, 0)
        dr = dict(drop_reasons.get(k, {}))
        if fresh_dups.get(cat, 0) > 0:
            dr["duplicate_in_higher_cat"] = fresh_dups[cat]
        funnel[k]["drop_reasons"] = dr

    if blockers:
        top_b_name, top_b_cnt = blockers.most_common(1)[0]
        funnel["top_blocker"] = f"{top_b_name} (removed {top_b_cnt} candidates)"

    room_cands = []
    for r in live_results:
        if tier_u == "TIER3_CRASH":
            break
        if _fval(r.get("atr1h_pct"), 0.0) < 1.2:
            continue
        if _fval(r.get("hi24_dist_pct"), -99.0) < 2.5:
            continue
        if _fval(r.get("vol_ratio_1h"), 99.0) > 1.6:
            continue
        if _fval(r.get("rsi_15m"), 99.0) > 68.0:
            continue
        room_cands.append(r)

    room_cands.sort(key=lambda x: (_fval(x.get("hi24_dist_pct"), 0.0), _fval(x.get("atr1h_pct"), 0.0)), reverse=True)
    room_rows, seen_room = [], set()
    for item in room_cands:
        sym_u = str(item.get("symbol", "")).strip().upper()
        if not sym_u or sym_u in seen_room:
            continue
        seen_room.add(sym_u)
        if len(room_rows) >= 5:
            break
        rc = dict(item)
        for p_col in ("entry", "sl", "t1", "t2", "tp1", "tp2", "price"):
            if p_col in rc and rc[p_col] not in ("", None):
                rc[p_col] = round_sig_price(rc[p_col], sig=6)
        bf = str(item.get("flags", "")).strip()
        rf = f"order=room_v1;room_rank_{len(room_rows) + 1}"
        rc["feed_bucket"] = "feed_room"
        rc["order_mode"] = "room_v1"
        rc["flags"] = f"{bf};{rf}" if bf else rf
        rc["scan_id"] = scan_id
        rc["scan_time"] = scan_time_iso
        rc["btc_tier"] = tier_u
        room_rows.append(rc)

    return fresh_rows + order_only_rows + old_rows + room_rows, funnel

def _utc_6h_block(ts_str):
    try:
        dt = datetime.fromisoformat(str(ts_str).strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return f"{dt.strftime('%Y-%m-%d')}_B{dt.hour // 6}"
    except Exception:
        return ""

def _extract_feed_cat(flags_str):
    for part in str(flags_str or "").split(";"):
        p = part.strip()
        if p.startswith("feed_cat_"):
            return p[len("feed_cat_"):]
    return ""

def _insufficient_stat_row(cat, tg, min_n, n_trades, updated_at_iso):
    return {
        "category": cat,
        "btc_tier_group": tg,
        "n_blocks": 0,
        "blocks_missing_to_30": min_n,
        "n_trades": n_trades,
        "avg_t1_r": "evidence insufficient",
        "avg_t2_r": "evidence insufficient",
        "avg_ctrl_r": "evidence insufficient",
        "excess_r": "evidence insufficient",
        "ci_lower": "evidence insufficient",
        "ci_upper": "evidence insufficient",
        "positive_weeks_streak": 0,
        "updated_at": updated_at_iso,
    }

def compute_category_stats(all_trades_df, updated_at_iso=""):
    min_n = int(FEED_RANK_CONFIG["MIN_SAMPLE_N"])
    if all_trades_df is None or all_trades_df.empty:
        return [
            _insufficient_stat_row(cat, tg, min_n, 0, updated_at_iso)
            for cat in CATEGORY_LABELS.keys()
            for tg in TIER_GROUPS
        ]

    df = all_trades_df.copy()
    closed = df[df["status"].isin(["TP", "BE", "SL", "EXPIRED"])].copy()
    if closed.empty:
        return compute_category_stats(pd.DataFrame(), updated_at_iso=updated_at_iso)

    entry = pd.to_numeric(closed["entry"], errors="coerce")
    sl = pd.to_numeric(closed["sl"], errors="coerce")
    fee = pd.to_numeric(closed["fee_pct"], errors="coerce").fillna(0.0)
    t1_pnl = pd.to_numeric(closed["t1_pnl_pct"], errors="coerce")
    t2_pnl = pd.to_numeric(closed["t2_pnl_pct"], errors="coerce")

    denom = ((entry - sl) / entry) * 100.0 + fee
    valid_d = denom.where(denom > 0.0, np.nan)
    closed["_r1"] = t1_pnl / valid_d
    closed["_r2"] = t2_pnl / valid_d
    closed["_block"] = [_utc_6h_block(x) for x in closed["opened_at"]]
    closed["_tier_u"] = closed["btc_tier"].astype(str).str.upper()

    ctrl_df = closed[
        (closed["source"] == "CTRL")
        & (closed["_block"] != "")
        & (closed["_r1"].notnull())
    ].copy()

    ctrl_block_means = {}
    for (blk, tg), grp in ctrl_df.groupby(["_block", "_tier_u"]):
        ctrl_block_means[(blk, tg)] = float(grp["_r1"].mean())

    flags_s = closed["flags"].astype(str)
    feed_df = closed[
        (closed["source"] == "feed")
        & (flags_s.str.contains("order=fresh_v1", na=False))
        & (closed["_block"] != "")
        & (closed["_r1"].notnull())
    ].copy()
    feed_df["_cat"] = [_extract_feed_cat(f) for f in feed_df["flags"]]

    out_rows = []
    for cat in CATEGORY_LABELS.keys():
        for tg in TIER_GROUPS:
            sub = feed_df[(feed_df["_cat"] == cat) & (feed_df["_tier_u"] == tg)]
            block_excess = []
            matched_cat_r1 = []
            matched_cat_r2 = []
            matched_ctrl_r1 = []

            for blk, b_grp in sub.groupby("_block"):
                if (blk, tg) not in ctrl_block_means:
                    continue
                c_r1 = float(b_grp["_r1"].mean())
                c_r2 = float(b_grp["_r2"].dropna().mean()) if b_grp["_r2"].notnull().any() else c_r1
                k_r1 = ctrl_block_means[(blk, tg)]
                block_excess.append(c_r1 - k_r1)
                matched_cat_r1.append(c_r1)
                matched_cat_r2.append(c_r2)
                matched_ctrl_r1.append(k_r1)

            n_blocks = len(block_excess)
            missing_b = max(0, min_n - n_blocks)
            n_trades = int(len(sub))

            if n_blocks == 0:
                out_rows.append(_insufficient_stat_row(cat, tg, min_n, n_trades, updated_at_iso))
                continue

            mean_ex = float(np.mean(block_excess))
            if n_blocks >= 2:
                sd_ex = float(np.std(block_excess, ddof=1))
                t_val = t_critical_95(n_blocks - 1)
                margin = t_val * (sd_ex / math.sqrt(n_blocks))
                ci_low = round(mean_ex - margin, 4)
                ci_high = round(mean_ex + margin, 4)
            else:
                ci_low, ci_high = "evidence insufficient", "evidence insufficient"

            out_rows.append({
                "category": cat,
                "btc_tier_group": tg,
                "n_blocks": n_blocks,
                "blocks_missing_to_30": missing_b,
                "n_trades": n_trades,
                "avg_t1_r": round(float(np.mean(matched_cat_r1)), 4),
                "avg_t2_r": round(float(np.mean(matched_cat_r2)), 4),
                "avg_ctrl_r": round(float(np.mean(matched_ctrl_r1)), 4),
                "excess_r": round(mean_ex, 4) if n_blocks >= min_n else f"{round(mean_ex, 4)} (evidence insufficient)",
                "ci_lower": ci_low,
                "ci_upper": ci_high,
                "positive_weeks_streak": 0,
                "updated_at": updated_at_iso,
            })

    return out_rows
