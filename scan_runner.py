import time
import random
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from engine import get_active_symbols, evaluate_btc_guard, analyze_coin, MODEL_VERSION
from momentum_guard import apply_momentum_safeguards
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

def _log_scan_batches(live_results, scan_id, exchange, btc_safe, btc_tier, capital, fee_pct, override_used, scan_source):
    batch_items = []
    actionable_list = [
        r for r in live_results
        if r.get("actionable") and can_show_entries(r, btc_safe, btc_tier, override_used)
    ][:10]

    for tp in actionable_list:
        tp["btc_tier"] = btc_tier
        sig_source = "MOM" if tp.get("is_momentum") else "auto"
        batch_items.append((tp, sig_source))

    if scan_source == "cron":
        shadow_candidates = [r for r in live_results if int(r.get("score", 0)) >= 2 and not r.get("actionable")]
        shadow_candidates.sort(key=lambda x: (int(x.get("score", 0)), float(x.get("pct", 0))), reverse=True)
        for sh in shadow_candidates[:15]:
            sh["btc_tier"] = btc_tier
            batch_items.append((sh, "shadow"))

        if live_results:
            ctrl_sample = random.sample(live_results, min(10, len(live_results)))
            for ct in ctrl_sample:
                ct["btc_tier"] = btc_tier
                batch_items.append((ct, "CTRL"))

    logged_count, skipped_invalid = 0, 0
    if batch_items:
        logged_count, skipped_invalid = ps.add_trades_batch(
            batch_items, capital, fee_pct, override_used=override_used, scan_id=scan_id
        )
    return actionable_list, logged_count, skipped_invalid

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
):
    t0 = time.time()
    scan_id = f"{exchange}-{int(t0)}"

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

    act_list, logged_count, skipped_invalid = _log_scan_batches(
        live_results,
        scan_id=scan_id,
        exchange=exchange,
        btc_safe=btc_safe,
        btc_tier=btc_tier,
        capital=capital,
        fee_pct=total_fee * 100,
        override_used=override_used,
        scan_source=scan_source,
    )

    ps.log_scan_summary({
        "scan_id": scan_id,
        "time": datetime.now(timezone.utc).isoformat(),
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
    })

    elapsed = round(time.time() - t0, 2)
    return {
        "scan_id": scan_id,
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
    }
