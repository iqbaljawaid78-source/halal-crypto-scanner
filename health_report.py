import os
import json
import hashlib
import requests
from datetime import datetime, timezone, date
import pandas as pd
import paper_store as ps
import engine
from feed_builder import FRESH_V1_CONFIG, FEED_RANK_CONFIG

RULES_HASH_FILE = "review/rules_state.json"

def _parse_iso(ts_str):
    try:
        dt = datetime.fromisoformat(str(ts_str).strip())
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except Exception:
        return None

def derive_rules_epoch(opened_at_str):
    dt = _parse_iso(opened_at_str)
    if dt is None:
        return "v3c"
    c_20 = datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc)
    c_22 = datetime(2026, 12, 22, 0, 0, 0, tzinfo=timezone.utc)
    if dt < c_20:
        return "v3a"
    if dt < c_22:
        return "v3b"
    return "v3c"

def get_rules_snapshot():
    return {
        "MODEL_VERSION": getattr(engine, "MODEL_VERSION", "unknown"),
        "MOM_RSI_BAND": "62.0<=rsi15<=71.0",
        "MOM_VOL_15M_MIN": 2.0,
        "STD_VOL_15M_MIN": 1.2,
        "MOM_ADX_1H_MIN": 22.0,
        "BULL_RSI4_MIN": "48.0(45.0_prev)",
        "BULL_24H_MIN": "-1.5%(-2.0%_prev)",
        "TIER2_SEVERE": "c4<e50_4&(24h<=-2.5%|rsi4<42.0)",
        "TIER3_CRASH": "24h<=-6.0%|4h<=-3.5%|(c4<e50_4&rsi4<34.0)",
        "FRESH_ATR1H_MIN": FRESH_V1_CONFIG["ATR1H_MIN"],
        "FRESH_RSI15_MAX": FRESH_V1_CONFIG["RSI15_MAX"],
        "FRESH_EMA20_MAX": FRESH_V1_CONFIG["EMA20_DIST_15M_MAX"],
        "FRESH_SLOPE3_MIN": FRESH_V1_CONFIG["RSI15_SLOPE3_MIN"],
        "FRESH_MOM_CROSS": FRESH_V1_CONFIG["MOM_CROSS_CANDLES_MAX"],
        "FRESH_RS24": f"{FRESH_V1_CONFIG['RS24_MIN']}..{FRESH_V1_CONFIG['RS24_MAX']}",
        "FRESH_RS6_MIN": FRESH_V1_CONFIG["RS6_MIN"],
        "FRESH_TM_CHG24": f"{FRESH_V1_CONFIG['TM_CHG24_MIN']}..{FRESH_V1_CONFIG['TM_CHG24_MAX']}",
        "LOG_TOP_PER_CAT": FEED_RANK_CONFIG["LOG_TOP_PER_CAT"],
        "SL_TARGET": "ATR_SL / T1=+1.4% / T2=+2.0% net",
    }

def get_current_rules_hash():
    snap = get_rules_snapshot()
    raw = json.dumps(snap, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]

def _check_rules_hash():
    snap = get_rules_snapshot()
    cur_h = get_current_rules_hash()
    prev_h, prev_snap, diffs = "none", {}, []
    if os.path.exists(RULES_HASH_FILE):
        try:
            with open(RULES_HASH_FILE, "r", encoding="utf-8") as f:
                old = json.load(f)
            prev_h = old.get("hash", "none")
            prev_snap = old.get("rules", {})
        except Exception:
            pass
    if prev_snap and prev_h != cur_h:
        for k, v in snap.items():
            if prev_snap.get(k) != v:
                diffs.append(f"{k}:{prev_snap.get(k)}->{v}")
    os.makedirs(os.path.dirname(RULES_HASH_FILE), exist_ok=True)
    try:
        with open(RULES_HASH_FILE, "w", encoding="utf-8") as f:
            json.dump({"hash": cur_h, "rules": snap}, f)
    except Exception:
        pass
    return snap, cur_h, prev_h, diffs
def _token_expiry_line():
    exp_s = os.environ.get("GITHUB_TOKEN_EXPIRES", "").strip()
    if not exp_s:
        try:
            import streamlit as st
            exp_s = str(st.secrets.get("GITHUB_TOKEN_EXPIRES", "")).strip()
        except Exception:
            pass
    if not exp_s:
        return "7. Token: GITHUB_TOKEN_EXPIRES not set"
    try:
        d_exp = date.fromisoformat(exp_s[:10])
        days_left = (d_exp - datetime.now(timezone.utc).date()).days
        warn = " [RED <=14d]" if days_left <= 14 else ""
        return f"7. Token expires: {d_exp.isoformat()} ({days_left} days left){warn}"
    except Exception:
        return f"7. Token expires: {exp_s} (unparsed date)"

def _fetch_red_runs_72h(now_dt):
    repo = os.environ.get("GITHUB_REPOSITORY", "iqbaljawaid78-source/halal-crypto-scanner").strip()
    tok = os.environ.get("GITHUB_TOKEN", "").strip()
    headers = {"Accept": "application/vnd.github+json"}
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    try:
        u = f"https://github.com{repo}/actions/workflows/refresh_trades.yml/runs?per_page=80"
        r = requests.get(u, headers=headers, timeout=6)
        if r.status_code != 200:
            return f"http_{r.status_code}"
        runs = r.json().get("workflow_runs", [])
        red_c, tot_c = 0, 0
        for run in runs:
            ct = _parse_iso(run.get("created_at"))
            if ct and (now_dt - ct).total_seconds() <= 259200:
                if run.get("status") == "completed":
                    tot_c += 1
                    if run.get("conclusion") not in ("success", "skipped"):
                        red_c += 1
        return f"{red_c}/{tot_c}"
    except Exception:
        return "unavailable"

def _history_dry_run_line():
    for cand in ("paper_trades_merged.csv", "review/paper_trades_merged.csv"):
        if os.path.exists(cand):
            try:
                up_df = pd.read_csv(cand, dtype=str, keep_default_na=False)
                ok, msg, st_d = ps.preview_merge_restore(up_df)
                if ok:
                    return f"8. History dry-run ({cand}): file={st_d['uploaded_rows']}, present={st_d['skipped_dups']}, to_add={st_d['new_rows']}, dups={st_d['skipped_dups']}"
                return f"8. History dry-run: {msg}"
            except Exception as e:
                return f"8. History dry-run err: {e}"
    return "8. History dry-run: paper_trades_merged.csv not in repo (upload via UI Restore)"

def build_health_report(runtime_meta=None):
    now_dt = datetime.now(timezone.utc)
    df = ps.load()
    sdf = ps.load_scans()

    cron_df = sdf[sdf["scan_source"].astype(str).str.strip().str.lower() == "cron"].copy() if (not sdf.empty and "scan_source" in sdf.columns) else pd.DataFrame()
    c_times = sorted([dt for dt in (_parse_iso(x) for x in cron_df.get("time", [])) if dt is not None])
    c_72_list = [t for t in c_times if (now_dt - t).total_seconds() <= 259200]
    c_24 = sum(1 for t in c_times if (now_dt - t).total_seconds() <= 86400)
    c_72 = len(c_72_list)
    first_72 = c_72_list[0].strftime("%Y-%m-%d %H:%M") if c_72_list else "none"
    last_72 = c_72_list[-1].strftime("%Y-%m-%d %H:%M") if c_72_list else "none"
    consec_missed = int((now_dt - c_times[-1]).total_seconds() // 3600) if c_times else 24

    gaps = []
    for i in range(1, len(c_times)):
        if c_times[i] >= now_dt - pd.Timedelta(hours=72):
            gm = (c_times[i] - c_times[i - 1]).total_seconds() / 60.0
            if gm > 90.0:
                gaps.append(f"{c_times[i-1].strftime('%d-%b %H:%M')}->{c_times[i].strftime('%H:%M')}({int(gm)}m)")
    if c_times:
        tail_gap_m = (now_dt - c_times[-1]).total_seconds() / 60.0
        if tail_gap_m > 90.0:
            gaps.append(f"{c_times[-1].strftime('%d-%b %H:%M')}->NOW({int(tail_gap_m)}m)")
    last_age = f"{(now_dt - c_times[-1]).total_seconds()/60.0:.1f}m" if c_times else "none"

    sids_24 = [str(x).strip() for x in cron_df.tail(24).get("scan_id", []) if str(x).strip()]
    sub24 = df[df["scan_id"].astype(str).str.strip().isin(set(sids_24))] if not df.empty else pd.DataFrame()
    ab_parts = []
    for ck, cl in [("momentum", "MOM"), ("watchlist", "WATCH"), ("rs", "RS"), ("top_movers", "TOP")]:
        f_pos, f0_o_pos, f_rows, fo_ord_rows, fo_rows = 0, 0, 0, 0, 0
        for sid in sids_24:
            ss = sub24[sub24["scan_id"].astype(str).str.strip() == sid]
            fs = ss[(ss["source"] == "feed") & (ss["flags"].astype(str).str.contains(f"feed_cat_{ck}", na=False))]
            fords = ss[(ss["source"] == "feed_order") & (ss["flags"].astype(str).str.contains(f"feed_cat_{ck}", na=False))]
            fos = ss[(ss["source"] == "feed_old") & (ss["flags"].astype(str).str.contains(f"feed_cat_{ck}", na=False))]
            f_rows += len(fs)
            fo_ord_rows += len(fords)
            fo_rows += len(fos)
            if len(fs) > 0:
                f_pos += 1
            elif len(fos) > 0:
                f0_o_pos += 1
        ab_parts.append(f"{cl}:f>0={f_pos},f0/o>0={f0_o_pos},rows(f/ord/old)={f_rows}/{fo_ord_rows}/{fo_rows}")

    fcols = ["rsi_15m_slope3", "rsi_1h", "ema20_dist_15m_pct", "chg_24h_pct", "hi24_dist_pct", "candles_since_rsi65_cross", "vol_ratio_1h", "btc_tier"]
    if not df.empty:
        df["_ep"] = [derive_rules_epoch(x) for x in df["opened_at"]]
        v3bc = df[df["_ep"].isin(["v3b", "v3c"])].copy()
    else:
        v3bc = pd.DataFrame()
    fill_v3bc = {}
    if not v3bc.empty:
        for c in fcols:
            non_emp = v3bc[v3bc[c].astype(str).str.strip() != ""]
            pct_f = round(len(non_emp) / len(v3bc) * 100, 1)
            first_t = str(non_emp["opened_at"].iloc[0])[:16] if not non_emp.empty else "never"
            fill_v3bc[c] = f"{pct_f}%(1st:{first_t})"

    snap, cur_h, prev_h, diffs = _check_rules_hash()

    tabs_rows = {"trades": len(df), "scans": len(sdf)}
    total_cells = len(df) * len(ps.COLS) + len(sdf) * len(ps.SCAN_COLS) + 12 * 13 + 20 * 12
    pct_10m = round(total_cells / 10_000_000 * 100, 3)
    open_cnt = int((df["status"] == "OPEN").sum()) if not df.empty else 0
    rows_24h = sum(1 for x in df.get("opened_at", []) if (dt := _parse_iso(x)) and (now_dt - dt).total_seconds() <= 86400)

    rm = runtime_meta or {}
    skip_inv = rm.get("skipped_invalid", 0)
    if "fail_rate" in rm and rm["fail_rate"] != "n/a":
        fail_rate = rm["fail_rate"]
    elif not cron_df.empty and "failed_count" in cron_df.columns and "scanned_count" in cron_df.columns:
        c24 = cron_df.tail(24)
        f_sum = pd.to_numeric(c24["failed_count"], errors="coerce").fillna(0).sum()
        s_sum = pd.to_numeric(c24["scanned_count"], errors="coerce").fillna(0).sum()
        tot_att = f_sum + s_sum
        fail_rate = f"{(f_sum / tot_att * 100.0):.1f}% ({int(f_sum)}/{int(tot_att)} last 24)" if tot_att > 0 else "0.0%"
    else:
        fail_rate = "0.0%"
    slow_runs = rm.get("slow_runs_72h", 0)
    red_runs = rm.get("red_runs_72h") or _fetch_red_runs_72h(now_dt)

    lines = [
        f"=== HEALTH REPORT ({now_dt.strftime('%Y-%m-%d %H:%M UTC')}) ===",
        f"1. Cadence: expected scans in 24 h = 24, actual = {c_24}, consecutive missed hours = {consec_missed} | 72h={c_72} ({first_72} .. {last_72}), last_age={last_age}, gaps>90m({len(gaps)}): {', '.join(gaps[-4:]) or 'none'}",
        f"2. A/B (last {len(sids_24)} cron): " + " | ".join(ab_parts),
        f"3. Fill% (all v3b+v3c={len(v3bc)}): {fill_v3bc}",
        f"4. RULES [hash={cur_h}, prev={prev_h}, epoch=v3c,         f"4. RULES [hash={cur_h}, prev={prev_h}, epoch=v3c, profile={getattr(engine, 'BTC_TIER_PROFILE', 'live')}]: ver={snap['MODEL_VERSION']}, mom_rsi={snap['MOM_RSI_BAND']}, mom_vol15>={snap['MOM_VOL_15M_MIN']}, std_vol15>=1.2, mom_adx1h>=22.0",]: ver={snap['MODEL_VERSION']}, mom_rsi={snap['MOM_RSI_BAND']}, mom_vol15>={snap['MOM_VOL_15M_MIN']}, std_vol15>=1.2, mom_adx1h>=22.0",
        f"   btc_tiers: bull_rsi4>={snap['BULL_RSI4_MIN']}, bull_24h>{snap['BULL_24H_MIN']}, tier2={snap['TIER2_SEVERE']}, crash={snap['TIER3_CRASH']}",
        f"   fresh_v1: atr1h>={snap['FRESH_ATR1H_MIN']}, rsi15<={snap['FRESH_RSI15_MAX']}, ema20<={snap['FRESH_EMA20_MAX']}, slope3>={snap['FRESH_SLOPE3_MIN']}, cross<={snap['FRESH_MOM_CROSS']}, rs24={snap['FRESH_RS24']}/rs6>={snap['FRESH_RS6_MIN']}, tm_chg24={snap['FRESH_TM_CHG24']}, {snap['SL_TARGET']}",
    ]
    if diffs:
        lines.append(f"   RULES CHANGED since last report: {', '.join(diffs)}")
    lines.extend([
        f"5. Sheet size: tabs={tabs_rows}, cells~{total_cells:,} ({pct_10m}% of 10M), open={open_cnt}, added_24h={rows_24h}",
        f"6. Errors: skipped_invalid={skip_inv}, api_fail_rate={fail_rate}, slow>90s={slow_runs}, red_runs_72h={red_runs}",
        _token_expiry_line(),
        _history_dry_run_line(),
    ])
    return "\n".join(lines[:60])
