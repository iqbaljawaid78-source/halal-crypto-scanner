import argparse
import ast
import json
import math
import os
import sys
import time
import traceback
from datetime import datetime, timezone

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

import paper_store as ps
from scan_runner import run_watchlist_scan
from feed_builder import compute_category_stats

STATE_FILE = "/tmp/cron_step_state.json"

def _load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def _save_state(data):
    st = _load_state()
    st.update(data)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(st, f)

def load_watchlist_without_streamlit():
    ui_path = os.path.join(ROOT_DIR, "ui_layout.py")
    with open(ui_path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=ui_path)
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "HALAL_COINS_LIST":
                    return ast.literal_eval(node.value)
    raise RuntimeError("HALAL_COINS_LIST not found in ui_layout.py")

def step_refresh():
    t0 = time.time()
    ok, status = ps.get_storage_status()
    print(f"Storage status: {status}")
    if not ok:
        _save_state({"refresh_ok": False, "refresh_reason": "Storage is not Google Sheets"})
        print("ERROR: Storage is not Google Sheets.")
        return 1

    try:
        df_before = ps.load(force_refresh=True)
        now_dt = datetime.now(timezone.utc)
        open_total = 0
        open_older_15m = 0
        if not df_before.empty:
            open_df = df_before[df_before["status"] == "OPEN"]
            open_total = int(len(open_df))
            for _, r in open_df.iterrows():
                try:
                    op_dt = datetime.fromisoformat(str(r.get("opened_at", "")).strip())
                    if op_dt.tzinfo is None:
                        op_dt = op_dt.replace(tzinfo=timezone.utc)
                    if (now_dt - op_dt).total_seconds() > 900:
                        open_older_15m += 1
                except Exception:
                    open_older_15m += 1

        updated, errs = ps.refresh_open_trades()
        elapsed = round(time.time() - t0, 2)
        print(f"Step A Refresh: {updated}/{open_total} open trades checked/updated (older_than_15m={open_older_15m}) in {elapsed}s.")
        for e in errs:
            print(f"Refresh note: {e}")

        if open_older_15m > 0 and updated == 0:
            reason = f"Open trades >15m exist ({open_older_15m}) but 0 were updated"
            _save_state({"refresh_ok": False, "refresh_reason": reason, "refresh_sec": elapsed})
            print(f"ERROR: {reason}")
            return 1

        _save_state({"refresh_ok": True, "refresh_reason": "OK", "refresh_sec": elapsed})
        return 0
    except Exception as exc:
        traceback.print_exc()
        _save_state({"refresh_ok": False, "refresh_reason": f"Exception: {exc}"})
        return 1
def step_scan():
    t0 = time.time()
    ok, status = ps.get_storage_status()
    if not ok:
        _save_state({"scan_ok": False, "scan_reason": "Storage is not Google Sheets"})
        print("ERROR: Storage is not Google Sheets.")
        return 1

    last_age_h = ps.get_last_cron_scan_age_hours(force_refresh=True)
    if last_age_h is not None and (last_age_h * 60.0) < 40.0:
        mins_ago = round(last_age_h * 60.0, 1)
        elapsed = round(time.time() - t0, 2)
        print(f"Step B Scan: SKIPPED (idempotent — last cron scan ran {mins_ago}m ago < 40m threshold).")
        _save_state({"scan_ok": True, "scan_reason": f"Skipped ({mins_ago}m ago)", "scan_sec": elapsed})
        return 0

    try:
        raw_watchlist = load_watchlist_without_streamlit()
        coins = [c.strip().upper() for c in raw_watchlist.split(",") if c.strip()]
        scan_out = run_watchlist_scan(
            coins_list=coins,
            exchange="Binance",
            total_fee=0.002,
            t1_net=0.014,
            t2_net=0.02,
            capital=100.0,
            override_used=False,
            scan_source="cron",
            max_workers=10,
        )

        live_cnt = len(scan_out["live_results"])
        failed_cnt = len(scan_out["failed_list"])
        attempted_cnt = live_cnt + failed_cnt
        fail_rate = (failed_cnt / attempted_cnt * 100.0) if attempted_cnt > 0 else 100.0
        act_cnt = len(scan_out["actionable_list"])
        log_cnt = scan_out["logged_count"]
        skipped_cnt = scan_out.get("skipped_invalid", 0)
        b_stats = scan_out.get("batch_stats", {})
        by_src = b_stats.get("by_source", {})
        skip_cd = b_stats.get("skipped_cooldown", 0)
        skip_dets = b_stats.get("skipped_details", [])
        btc_t = scan_out["btc_tier"]
        sid = scan_out["scan_id"]
        now_iso = scan_out.get("scan_time_iso") or datetime.now(timezone.utc).isoformat()

        print(
            f"Step B Scan: scan_id={sid} | scan_source=cron | BTC_Tier={btc_t} | "
            f"Live={live_cnt} | Failed={failed_cnt} ({fail_rate:.1f}%) | "
            f"Actionable={act_cnt} | NewRowsLogged={log_cnt} | SkippedInvalidRows={skipped_cnt} | ScanTime={scan_out['elapsed']}s"
        )
        print(
            f"NewRowsLogged Breakdown -> actionable={by_src.get('actionable', 0)} | "
            f"shadow={by_src.get('shadow', 0)} | CTRL={by_src.get('CTRL', 0)} | "
            f"feed={by_src.get('feed', 0)} | feed_old={by_src.get('feed_old', 0)} | "
            f"skipped_cooldown={skip_cd}"
        )
        if skip_dets:
            print("Cooldown Blockers:", " | ".join(skip_dets))

        if skipped_cnt > 0:
            reason = f"{skipped_cnt} invalid trade rows were skipped"
            _save_state({"scan_ok": False, "scan_reason": reason})
            print(f"ERROR: {reason}")
            return 1

        if live_cnt == 0 or fail_rate > 20.0:
            reason = f"Feed failure rate too high ({fail_rate:.1f}% failed, live={live_cnt})"
            _save_state({"scan_ok": False, "scan_reason": reason})
            print(f"ERROR: {reason}")
            return 1
        feed_tabs_ok = True
        feed_tabs_err = ""
        try:
            ranked_all = scan_out.get("ranked_all", [])
            funnel = scan_out.get("funnel", {})
            top_feed_rows = [
                {
                    "category": r["feed_category"],
                    "coin": r["symbol"],
                    "exchange": "Binance",
                    "scan_id": sid,
                    "scan_time": now_iso,
                    "entry": r["entry"],
                    "sl": r["sl"],
                    "t1": r["t1"],
                    "t2": r["t2"],
                    "btc_tier": btc_t,
                    "rank": r["feed_rank"],
                    "flags": r["flags"],
                }
                for r in ranked_all
                if r.get("feed_bucket") == "feed"
            ]
            old_feed_cnt = sum(1 for r in ranked_all if r.get("feed_bucket") == "feed_old")
            ps.write_latest_feed_tab(top_feed_rows)

            all_trades_df = ps.load(force_refresh=True)
            stats_rows = compute_category_stats(all_trades_df, updated_at_iso=now_iso)
            ps.write_category_stats_tab(stats_rows)

            m_f = funnel.get("MOM", {"eligible": 0, "passed": 0, "written": 0, "drop_reasons": {}})
            w_f = funnel.get("WATCH", {"eligible": 0, "passed": 0, "written": 0, "drop_reasons": {}})
            r_f = funnel.get("RS", {"eligible": 0, "passed": 0, "written": 0, "drop_reasons": {}})
            t_f = funnel.get("TOP", {"eligible": 0, "passed": 0, "written": 0, "drop_reasons": {}})
            print(
                f"Feed Funnel -> MOM: eligible={m_f['eligible']} passed={m_f['passed']} written={m_f['written']} drop={m_f.get('drop_reasons', {})} | "
                f"WATCH: eligible={w_f['eligible']} passed={w_f['passed']} written={w_f['written']} drop={w_f.get('drop_reasons', {})} | "
                f"RS: eligible={r_f['eligible']} passed={r_f['passed']} written={r_f['written']} drop={r_f.get('drop_reasons', {})} | "
                f"TOP: eligible={t_f['eligible']} passed={t_f['passed']} written={t_f['written']} drop={t_f.get('drop_reasons', {})}"
            )
            print(f"Top filter blocker: {funnel.get('top_blocker', 'none')}")

            mom_old_disp = [r for r in ranked_all if r.get("feed_bucket") == "feed_old" and "feed_cat_momentum" in str(r.get("flags", ""))]
            mom_fresh_disp = [r for r in ranked_all if r.get("feed_bucket") == "feed" and "feed_cat_momentum" in str(r.get("flags", ""))]
            print("Momentum Final Order (old):", [(r["symbol"], r.get("rsi_15m"), r.get("mom_fresh_dist"), r.get("vol_ratio_1h")) for r in mom_old_disp])
            print("Momentum Final Order (fresh_v1):", [(r["symbol"], r.get("rsi_15m"), r.get("candles_since_rsi65_cross"), r.get("ema20_dist_15m_pct"), r.get("vol_ratio_1h")) for r in mom_fresh_disp])

            just_written = all_trades_df[all_trades_df["scan_id"].astype(str) == str(sid)]
            new_cols = ["rsi_15m_slope3", "rsi_1h", "ema20_dist_15m_pct", "chg_24h_pct", "hi24_dist_pct", "candles_since_rsi65_cross"]
            non_empty_counts = {c: int((just_written[c].astype(str).str.strip() != "").sum()) for c in new_cols if c in just_written.columns}
            src_counts = just_written["source"].value_counts().to_dict() if not just_written.empty else {}
            print(f"New Columns Non-Empty (rows={len(just_written)}, by_source={src_counts}): {non_empty_counts}")

            sdf_all = ps.load_scans()
            cron_s = sdf_all[sdf_all["scan_source"].astype(str).str.strip().str.lower() == "cron"].tail(24)
            sids_24 = list(cron_s["scan_id"].astype(str).str.strip())
            f_zero_old_pos = 0
            for x_sid in sids_24:
                sub_s = all_trades_df[all_trades_df["scan_id"].astype(str).str.strip() == x_sid]
                f_cnt = int((sub_s["source"] == "feed").sum())
                fo_cnt = int((sub_s["source"] == "feed_old").sum())
                if f_cnt == 0 and fo_cnt > 0:
                    f_zero_old_pos += 1
            print(f"A/B Balance (last {len(sids_24)} cron scans): feed=0 & feed_old>0 in {f_zero_old_pos}/{len(sids_24)} scans")

            last5_sids = set(sids_24[-5:])
            rows_last5 = int(all_trades_df["scan_id"].astype(str).str.strip().isin(last5_sids).sum())
            avg_per_scan = round(rows_last5 / max(1, len(last5_sids)), 2)
            print(f"Measured Rows-Per-Scan (last {len(last5_sids)} cron scans): total={rows_last5} | avg={avg_per_scan} rows/scan")

            empty_c, total_c = ps.get_recent_empty_feed_stats(last_n=24)
            pct_empty = (empty_c / total_c * 100.0) if total_c > 0 else 0.0
            print(
                f"Step B Feed Tabs: latest_feed_rows={len(top_feed_rows)} | feed_old_candidates={old_feed_cnt} | "
                f"category_stats_rows={len(stats_rows)} | "
                f"Empty feed share (last {total_c} tracked cron runs): {empty_c}/{total_c} ({pct_empty:.1f}%)"
            )
        except Exception as fe:
            feed_tabs_ok = False
            feed_tabs_err = str(fe)
            print("ERROR in Feed Tabs step (full traceback below):")
            traceback.print_exc()

        elapsed = round(time.time() - t0, 2)
        if not feed_tabs_ok:
            _save_state({"scan_ok": False, "scan_reason": f"Feed tabs error: {feed_tabs_err}", "scan_sec": elapsed})
            return 1

        _save_state({"scan_ok": True, "scan_reason": "OK", "scan_sec": elapsed})
        return 0
    except Exception as exc:
        traceback.print_exc()
        _save_state({"scan_ok": False, "scan_reason": f"Scan exception: {exc}"})
        return 1

def step_summary():
    from health_report import build_health_report
    st = _load_state()
    ref_ok = bool(st.get("refresh_ok", False))
    scn_ok = bool(st.get("scan_ok", False))
    scn_reason = str(st.get("scan_reason", "did not run"))
    tot_sec = round(float(st.get("refresh_sec", 0.0)) + float(st.get("scan_sec", 0.0)), 2)
    billed_mins = max(1, math.ceil(tot_sec / 60.0))

    lines = [
        "========== CRON FINAL SUMMARY ==========",
        f"Step A (Refresh Open Trades): {'PASS' if ref_ok else 'FAIL'} ({st.get('refresh_reason', 'did not run')})",
        f"Step B (Headless Scan & Feed): {'PASS' if scn_ok else 'FAIL'} ({scn_reason})",
        f"TOTAL SCRIPT RUNTIME: {tot_sec}s (est. script billed minutes: {billed_mins})",
    ]
    if "skip" in scn_reason.lower():
        lines.append(f"SKIP REASON LOGGED: {scn_reason}")
    print("\n".join(lines), flush=True)

    try:
        hr_text = build_health_report(runtime_meta={
            "skipped_invalid": st.get("skipped_invalid", 0),
            "fail_rate": st.get("fail_rate", "n/a"),
        })
        print("\n" + hr_text, flush=True)
    except Exception as he:
        print(f"Health report error: {he}", flush=True)

    if datetime.now(timezone.utc).hour == 0:
        try:
            from feature_study import build_feature_study_report
            print("\n" + build_feature_study_report(), flush=True)
        except Exception as fse:
            print(f"Feature study error: {fse}", flush=True)

    age_h = ps.get_last_cron_scan_age_hours(force_refresh=True)
    if age_h is not None and age_h > 3.0:
        print(f"ERROR: Stale cron scan ({age_h:.1f}h > 3.0h) after skip/failure. Marking workflow RED for GitHub email alert.", flush=True)
        return 1

    if tot_sec > 120.0:
        print(f"ERROR: Runtime {tot_sec}s exceeded 120s (2-minute) limit.", flush=True)
        return 1
    if not ref_ok or not scn_ok:
        print("ERROR: One or more independent steps failed. Marking workflow run RED.", flush=True)
        return 1
    print("SUCCESS: All cron steps passed.", flush=True)
    return 0
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", required=True, choices=["refresh", "scan", "summary"])
    args = parser.parse_args()
    if args.step == "refresh":
        sys.exit(step_refresh())
    elif args.step == "scan":
        sys.exit(step_scan())
    elif args.step == "summary":
        sys.exit(step_summary())


