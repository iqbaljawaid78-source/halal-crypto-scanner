import time
import random
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from engine import get_active_symbols, evaluate_btc_guard, analyze_coin, MODEL_VERSION
from momentum_guard import apply_momentum_safeguards
from feed_builder import build_ranked_candidates
import paper_store as ps

def can_show_entries(item_dict, btc_safe, btc_tier, override_active=False):
    if btc_tier == "TIER3_CRASH":
        return False
    if btc_tier == "BULLISH" and btc_safe:
        return True
    if not override_active:
        return False
    if btc_tier == "TIER2_SEVERE":
        return bool(item_dict.get("bearish_smart_ok"))
    return True

def _log_scan_batches(
    live_results,
    scan_id,
    scan_time_iso,
    exchange,
    btc_safe,
    btc_tier,
    btc_1h_df,
    watchlist_coins,
    capital,
    fee_pct,
    t1_net,
    t2_net,
    override_used,
    scan_source,
):
    batch_items = []
    actionable_list = [
        r for r in live_results
        if r.get("actionable") and can_show_entries(r, btc_safe, btc_tier, override_used)
    ][:10]

    for tp in actionable_list:
        tp["btc_tier"] = btc_tier
        sig_source = "MOM" if tp.get("is_momentum") else "auto"
        batch_items.append((tp, sig_source))

    ranked_all = []
    funnel = {
        "MOM": {"eligible": 0, "passed": 0, "written": 0},
        "WATCH": {"eligible": 0, "passed": 0, "written": 0},
        "RS": {"eligible": 0, "passed": 0, "written": 0},
        "TOP": {"eligible": 0, "passed": 0, "written": 0},
        "top_blocker": "none (0 removed)",
    }

    if scan_source == "cron":
        shadow_candidates = [r for r in live_results if int(r.get("score", 0)) >= 2 and not r.get("actionable")]
        shadow_candidates.sort(key=lambda x: (int(x.get("score", 0)), float(x.get("pct", 0))), reverse=True)
        for sh in shadow_candidates[:8]:
            sh["btc_tier"] = btc_tier
            batch_items.append((sh, "shadow"))

        if live_results:
            ctrl_sample = random.sample(live_results, min(10, len(live_results)))
            for ct in ctrl_sample:
                ct["btc_tier"] = btc_tier
                batch_items.append((ct, "CTRL"))

        ranked_all, funnel = build_ranked_candidates(
            live_results=live_results,
            btc_1h_df=btc_1h_df,
            btc_tier=btc_tier,
            exchange=exchange,
            watchlist_coins=watchlist_coins,
            t1_net=t1_net,
            t2_net=t2_net,
            fee_pct=fee_pct,
            scan_id=scan_id,
            scan_time_iso=scan_time_iso,
        )
        for fr in ranked_all:
            bucket = fr.get("feed_bucket", "feed")
            if bucket in ("feed", "feed_order", "feed_old", "feed_room"):
                batch_items.append((fr, bucket))

    batch_stats = {
        "logged_total": 0,
        "skipped_invalid": 0,
        "skipped_cooldown": 0,
        "by_source": {"actionable": 0, "shadow": 0, "CTRL": 0, "feed": 0, "feed_order": 0, "feed_old": 0, "feed_room": 0, "feed_rest": 0},
    }
    if batch_items:
        batch_stats = ps.add_trades_batch_detailed(
            batch_items, capital, fee_pct, override_used=override_used, scan_id=scan_id
        )
    logged_count = batch_stats["logged_total"]
    skipped_invalid = batch_stats["skipped_invalid"]
    return actionable_list, logged_count, skipped_invalid, ranked_all, funnel, batch_stats
def run_watchlist_scan(
    coins_list,
    exchange="Binance",
    total_fee=0.002,
    t1_net=0.014,
    t2_net=0.02,
    capital=100.0,
    override_used=False,
    scan_source="app",
    max_workers=12,
    btc_eval=None,
    custom_sl_pct=0.0,
):
    t0 = time.time()
    scan_id = f"{exchange}-{int(t0)}"
    scan_time_iso = datetime.now(timezone.utc).isoformat()

    if btc_eval is not None:
        btc_safe, btc_tier, btc_status, btc_metrics, btc_1h_df = btc_eval
    else:
        prev_tier = ps.get_last_btc_tier()
        btc_safe, btc_tier, btc_status, btc_metrics, btc_1h_df = evaluate_btc_guard(
            exchange, previous_tier=prev_tier
        )

    raw_list = list(dict.fromkeys([c.strip().upper() for c in coins_list if str(c).strip()]))
    active_map = get_active_symbols(exchange)
    scan_list = [c for c in raw_list if c in active_map] if active_map else raw_list

    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [
            ex.submit(
                analyze_coin,
                c,
                exchange,
                btc_safe,
                total_fee,
                t1_net,
                t2_net,
                capital,
                active_map.get(c, 0),
                btc_tier,
                custom_sl_pct,
            )
            for c in scan_list
        ]
        for f in as_completed(futs):
            res_item = f.result()
            if res_item:
                res_item["scan_id"] = scan_id
                res_item["btc_tier"] = btc_tier
                if res_item.get("is_momentum"):
                    res_item = apply_momentum_safeguards(
                        res_item,
                        total_fee * 100,
                        df_15m=res_item.get("m15_df"),
                        rsi_15m=res_item.get("rsi_15m"),
                    )
                    res_item["btc_tier"] = btc_tier
                results.append(res_item)

    dead_list = [r for r in results if r.get("dead") and r.get("status_type") == "dead"]
    new_list = [r for r in results if r.get("dead") and r.get("status_type") == "new listing"]
    failed_list = [r for r in results if r.get("dead") and r.get("status_type") == "failed"]
    live_results = [r for r in results if not r.get("dead")]

    live_results.sort(
        key=lambda x: (x.get("is_momentum", False), x["score"], x["pct"], x["q_vol"]),
        reverse=True,
    )

    act_list, logged_count, skipped_invalid, ranked_all, funnel, batch_stats = _log_scan_batches(
        live_results,
        scan_id=scan_id,
        scan_time_iso=scan_time_iso,
        exchange=exchange,
        btc_safe=btc_safe,
        btc_tier=btc_tier,
        btc_1h_df=btc_1h_df,
        watchlist_coins=scan_list,
        capital=capital,
        fee_pct=total_fee * 100,
        t1_net=t1_net,
        t2_net=t2_net,
        override_used=override_used,
        scan_source=scan_source,
    )

    top_feed_cnt = sum(1 for r in ranked_all if r.get("feed_bucket") == "feed")
    ps.log_scan_summary({
        "scan_id": scan_id,
        "time": scan_time_iso,
        "exchange": exchange,
        "model_version": MODEL_VERSION,
        "scan_source": scan_source,
        "btc_tier": btc_tier,
        "btc_24h_change": btc_metrics.get("btc_24h_change", ""),
        "btc_rsi_4h": btc_metrics.get("btc_rsi_4h", ""),
        "btc_adx_4h": btc_metrics.get("btc_adx_4h", ""),
        "btc_ema_state_1h": btc_metrics.get("btc_ema_state_1h", ""),
        "btc_ema_state_4h": btc_metrics.get("btc_ema_state_4h", ""),
        "scanned_count": len(live_results),
        "dead_count": len(dead_list),
        "new_listing_count": len(new_list),
        "failed_count": len(failed_list),
        "actionable_count": len(act_list),
        "feed_rows_count": top_feed_cnt if scan_source == "cron" else "",
    })

    elapsed = round(time.time() - t0, 2)
    return {
        "scan_id": scan_id,
        "scan_time_iso": scan_time_iso,
        "elapsed": elapsed,
        "btc_safe": btc_safe,
        "btc_tier": btc_tier,
        "btc_status": btc_status,
        "btc_metrics": btc_metrics,
        "btc_1h_df": btc_1h_df,
        "live_results": live_results,
        "dead_list": dead_list,
        "new_list": new_list,
        "failed_list": failed_list,
        "actionable_list": act_list,
        "logged_count": logged_count,
        "skipped_invalid": skipped_invalid,
        "batch_stats": batch_stats,
        "ranked_all": ranked_all,
        "funnel": funnel,
    }
