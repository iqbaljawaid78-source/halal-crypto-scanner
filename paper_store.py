import os
import json
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
from paper_engine import fetch_candles, evaluate
from engine import MODEL_VERSION

try:
    import streamlit as st
except Exception:
    st = None

try:
    import gspread
    from google.oauth2.service_account import Credentials
except Exception:
    gspread = None
    Credentials = None

FILE = "paper_trades.csv"
SCANS_FILE = "scans_log.csv"
LATEST_FEED_FILE = "latest_feed.csv"
CAT_STATS_FILE = "category_stats.csv"

COLS = [
    "id", "symbol", "exchange", "source",     "id", "symbol", "exchange", "source", "model_version", "eval_version", "rules_hash", "scan_id",

    "opened_at", "entry", "sl", "t1", "t2", "exit_target", "est_hours", "est_hours_alt",
    "score_n", "score_pts", "tier", "btc_state", "btc_tier", "override",
    "vol_ratio", "vol_ratio_1h", "vol_pct_1h",
    "passed_filters", "filter_reason", "flags",
    "rsi_15m", "rsi_15m_slope3", "rsi_1h", "ema20_dist_15m_pct",
    "chg_24h_pct", "hi24_dist_pct", "candles_since_rsi65_cross",
    "adx_1h", "atr1h_pct",
    "candles_used", "last_candle_time",
    "capital", "fee_pct", "status", "closed_at", "exit_price", "hit_hours",
    "pnl_pct", "pnl_usdt", "runup_pct", "drawdown_pct", "time_verdict",
    "t1_status", "t1_pnl_pct", "t1_pnl_usdt", "t1_hit_h", "t1_verdict",
    "t2_status", "t2_pnl_pct", "t2_pnl_usdt", "t2_hit_h", "t2_verdict"
]

SCAN_COLS = [
    "scan_id", "time", "exchange", "model_version", "scan_source",
    "btc_tier", "btc_24h_change", "btc_rsi_4h", "btc_adx_4h",
    "btc_ema_state_1h", "btc_ema_state_4h",
    "scanned_count", "dead_count", "new_listing_count", "failed_count", "actionable_count",
    "feed_rows_count"
]

LATEST_FEED_COLS = [
    "category", "coin", "exchange", "scan_id", "scan_time",
    "entry", "sl", "t1", "t2", "btc_tier", "rank", "flags"
]

CAT_STATS_COLS = [
    "category", "btc_tier_group", "n_blocks", "blocks_missing_to_30", "n_trades",
    "avg_t1_r", "avg_t2_r", "avg_ctrl_r", "excess_r", "ci_lower", "ci_upper",
    "positive_weeks_streak", "updated_at"
]

VALID_BTC_TIERS = {"BULLISH", "TIER1_MILD", "TIER2_SEVERE", "TIER3_CRASH"}
REQUIRED_RESTORE_COLS = {"id", "symbol", "exchange", "opened_at", "entry", "sl", "t1", "status"}
_G_BASE = "https://www." + "googleapis" + ".com/auth/"
SCOPES = [
    _G_BASE + "spreadsheets",
    _G_BASE + "drive",
]

_READ_CACHE = {"ts": 0.0, "df": None}
_SCAN_TIER_CACHE = {"ts": 0.0, "tier": None}
_CRON_AGE_CACHE = {"ts": 0.0, "age_h": None}
_FEED_CACHE = {"ts": 0.0, "df": None}
_STATS_CACHE = {"ts": 0.0, "df": None}
READ_CACHE_TTL = 45.0

def now_utc():
    return datetime.now(timezone.utc)

def _clear_read_cache():
    _READ_CACHE["ts"] = 0.0
    _READ_CACHE["df"] = None

def _clear_scan_cache():
    _SCAN_TIER_CACHE["ts"] = 0.0
    _SCAN_TIER_CACHE["tier"] = None
    _CRON_AGE_CACHE["ts"] = 0.0
    _CRON_AGE_CACHE["age_h"] = None

def _col_letter(n):
    res = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(65 + rem) + res
    return res

def _get_gsheet_creds():
    url = os.environ.get("GSHEET_URL", "").strip()
    raw_sa = os.environ.get("GCP_SERVICE_ACCOUNT", "").strip()

    if (not url or not raw_sa) and st is not None:
        try:
            if not url and "GSHEET_URL" in st.secrets:
                url = str(st.secrets["GSHEET_URL"]).strip()
            if not raw_sa:
                if "GCP_SERVICE_ACCOUNT" in st.secrets:
                    val = st.secrets["GCP_SERVICE_ACCOUNT"]
                    raw_sa = json.dumps(dict(val)) if not isinstance(val, str) else val.strip()
                elif "gcp_service_account" in st.secrets:
                    raw_sa = json.dumps(dict(st.secrets["gcp_service_account"]))
        except Exception:
            pass

    if not url or not raw_sa or gspread is None or Credentials is None:
        return None, None
    try:
        info = json.loads(raw_sa) if isinstance(raw_sa, str) else dict(raw_sa)
        if "private_key" in info and isinstance(info["private_key"], str):
            info["private_key"] = info["private_key"].replace("\\n", "\n")
        return url, info
    except Exception:
        return None, None

def get_storage_status():
    url, info = _get_gsheet_creds()
    if url and info:
        return True, "Storage: Google Sheets"
    return False, "Storage: temporary local file (data is lost on restart)"
def _gsheet_retry(fn, retries=3):
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as e:
            msg = str(e)
            if any(code in msg for code in ("429", "500", "502", "503", "Quota")) and attempt < retries:
                time.sleep(1.5 * (2 ** attempt))
                continue
            raise

def _open_spreadsheet():
    url, info = _get_gsheet_creds()
    if not url or not info:
        return None
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    gc = gspread.authorize(creds)
    return _gsheet_retry(lambda: gc.open_by_url(url))

def _open_worksheet():
    sh = _open_spreadsheet()
    return sh.sheet1 if sh is not None else None

def _open_named_worksheet(title, cols_list, default_rows=200):
    sh = _open_spreadsheet()
    if sh is None:
        return None
    try:
        return _gsheet_retry(lambda: sh.worksheet(title))
    except Exception:
        ws = _gsheet_retry(lambda: sh.add_worksheet(title=title, rows=default_rows, cols=len(cols_list)))
        _gsheet_retry(lambda: ws.update(range_name=f"A1:{_col_letter(len(cols_list))}1", values=[cols_list], value_input_option="RAW"))
        return ws

def _open_scans_worksheet():
    return _open_named_worksheet("scans", SCAN_COLS, default_rows=1000)

def normalize_df(df):
    for c in COLS:
        if c not in df.columns:
            df[c] = ""
    df = df[COLS].copy()
    for c in COLS:
        df[c] = df[c].astype(str).replace({"nan": "", "None": "", "NaN": ""})
    df["source"] = df["source"].replace("", "legacy")
    df["model_version"] = df["model_version"].replace("", "v1-live-candle")
    df["override"] = df["override"].replace("", "OFF")
    df["btc_state"] = df["btc_state"].replace("", "UNKNOWN")
    df["btc_tier"] = df["btc_tier"].replace("", "UNKNOWN")
    for i, r in df.iterrows():
        if r["t1_status"] == "" and r["status"] in ("TP", "SL", "EXPIRED", "BE"):
            df.at[i, "t1_status"] = r["status"]
            df.at[i, "t1_pnl_pct"] = r["pnl_pct"]
            df.at[i, "t1_pnl_usdt"] = r["pnl_usdt"]
            df.at[i, "t1_hit_h"] = r["hit_hours"]
            df.at[i, "t1_verdict"] = r["time_verdict"]
            df.at[i, "t2_status"] = r["status"]
            df.at[i, "t2_pnl_pct"] = r["pnl_pct"]
            df.at[i, "t2_pnl_usdt"] = r["pnl_usdt"]
            df.at[i, "t2_hit_h"] = r["hit_hours"]
            df.at[i, "t2_verdict"] = r["time_verdict"]
    return df

def _ensure_headers(ws, expected_cols=COLS):
    vals = _gsheet_retry(lambda: ws.get_all_values())
    if not vals:
        if ws.col_count < len(expected_cols):
            _gsheet_retry(lambda: ws.add_cols(len(expected_cols) - ws.col_count))
        _gsheet_retry(lambda: ws.update(range_name=f"A1:{_col_letter(len(expected_cols))}1", values=[expected_cols], value_input_option="RAW"))
        return expected_cols, []

    headers = [str(h).strip() for h in vals[0]]
    missing = [c for c in expected_cols if c not in headers]
    if missing:
        new_headers = headers + missing
        if ws.col_count < len(new_headers):
            _gsheet_retry(lambda: ws.add_cols(len(new_headers) - ws.col_count))
        _gsheet_retry(lambda: ws.update(range_name=f"A1:{_col_letter(len(new_headers))}1", values=[new_headers], value_input_option="RAW"))
        headers = new_headers
    return headers, vals[1:]

def _load_local():
    if os.path.exists(FILE):
        try:
            df = pd.read_csv(FILE, dtype=str, keep_default_na=False)
            return normalize_df(df)
        except Exception:
            pass
    return pd.DataFrame(columns=COLS)

def _save_local(df):
    df = normalize_df(df)
    df.to_csv(FILE, index=False)

def load(force_refresh=False):
    is_gs, _ = get_storage_status()
    if not is_gs:
        return _load_local()

    now_s = time.time()
    if not force_refresh and _READ_CACHE["df"] is not None and (now_s - _READ_CACHE["ts"]) < READ_CACHE_TTL:
        return _READ_CACHE["df"].copy()

    ws = _open_worksheet()
    headers, data_rows = _ensure_headers(ws, COLS)
    if not data_rows:
        empty_df = pd.DataFrame(columns=COLS)
        _READ_CACHE["ts"] = now_s
        _READ_CACHE["df"] = empty_df
        return empty_df.copy()

    padded = []
    hlen = len(headers)
    for r in data_rows:
        row_strs = [str(x) for x in r]
        if len(row_strs) < hlen:
            row_strs += [""] * (hlen - len(row_strs))
        elif len(row_strs) > hlen:
            row_strs = row_strs[:hlen]
        padded.append(row_strs)

    raw_df = pd.DataFrame(padded, columns=headers)
    norm = normalize_df(raw_df)
    _READ_CACHE["ts"] = now_s
    _READ_CACHE["df"] = norm
    return norm.copy()
def load_scans():
    is_gs, _ = get_storage_status()
    if is_gs:
        try:
            ws_s = _open_scans_worksheet()
            headers, rows = _ensure_headers(ws_s, SCAN_COLS)
            if not rows:
                return pd.DataFrame(columns=SCAN_COLS)
            hlen = len(headers)
            padded = [(r + [""] * (hlen - len(r)))[:hlen] for r in rows]
            raw = pd.DataFrame(padded, columns=headers)
            for c in SCAN_COLS:
                if c not in raw.columns:
                    raw[c] = ""
            return raw[SCAN_COLS].copy()
        except Exception:
            return pd.DataFrame(columns=SCAN_COLS)
    if os.path.exists(SCANS_FILE):
        try:
            raw = pd.read_csv(SCANS_FILE, dtype=str, keep_default_na=False)
            for c in SCAN_COLS:
                if c not in raw.columns:
                    raw[c] = ""
            return raw[SCAN_COLS].copy()
        except Exception:
            pass
    return pd.DataFrame(columns=SCAN_COLS)

def get_last_btc_tier(force_refresh=False):
    now_s = time.time()
    if not force_refresh and _SCAN_TIER_CACHE["ts"] > 0 and (now_s - _SCAN_TIER_CACHE["ts"]) < READ_CACHE_TTL:
        return _SCAN_TIER_CACHE["tier"]

    sdf = load_scans()
    last_tier = None
    if not sdf.empty and "btc_tier" in sdf.columns:
        valid_t = [str(x).strip().upper() for x in sdf["btc_tier"] if str(x).strip().upper() in VALID_BTC_TIERS]
        if valid_t:
            last_tier = valid_t[-1]

    _SCAN_TIER_CACHE["ts"] = now_s
    _SCAN_TIER_CACHE["tier"] = last_tier
    return last_tier

def get_last_cron_scan_age_hours(force_refresh=False):
    now_s = time.time()
    if not force_refresh and _CRON_AGE_CACHE["ts"] > 0 and (now_s - _CRON_AGE_CACHE["ts"]) < READ_CACHE_TTL:
        return _CRON_AGE_CACHE["age_h"]

    sdf = load_scans()
    age_h = None
    if not sdf.empty and "time" in sdf.columns:
        cron_df = sdf[sdf["scan_source"].astype(str).str.strip().str.lower() == "cron"] if "scan_source" in sdf.columns else sdf
        if not cron_df.empty:
            now_dt = now_utc()
            for t_str in reversed(cron_df["time"].tolist()):
                try:
                    dt = datetime.fromisoformat(str(t_str).strip())
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    age_h = max(0.0, (now_dt - dt).total_seconds() / 3600.0)
                    break
                except Exception:
                    continue

    _CRON_AGE_CACHE["ts"] = now_s
    _CRON_AGE_CACHE["age_h"] = age_h
    return age_h

def get_recent_empty_feed_stats(last_n=24):
    sdf = load_scans()
    if sdf.empty or "feed_rows_count" not in sdf.columns:
        return 0, 0
    cron_df = sdf[sdf["scan_source"].astype(str).str.strip().str.lower() == "cron"].copy()
    valid = cron_df[cron_df["feed_rows_count"].astype(str).str.strip() != ""].tail(last_n)
    if valid.empty:
        return 0, 0
    empty_cnt = 0
    for val in valid["feed_rows_count"]:
        try:
            if int(float(str(val).strip())) == 0:
                empty_cnt += 1
        except Exception:
            pass
    return empty_cnt, int(len(valid))

def log_scan_summary(scan_row):
    row_dict = {c: str(scan_row.get(c, "")) for c in SCAN_COLS}
    is_gs, _ = get_storage_status()
    if is_gs:
        ws_s = _open_scans_worksheet()
        headers, data_rows = _ensure_headers(ws_s, SCAN_COLS)
        vals = [[str(row_dict.get(h, "")) for h in headers]]
        needed = 1 + len(data_rows) + 1
        if ws_s.row_count < needed:
            _gsheet_retry(lambda: ws_s.add_rows(needed - ws_s.row_count + 50))
        _gsheet_retry(lambda: ws_s.append_rows(vals, value_input_option="RAW"))
    else:
        sdf = load_scans()
        new_s = pd.DataFrame([row_dict])
        sdf = new_s if sdf.empty else pd.concat([sdf, new_s], ignore_index=True)
        sdf.to_csv(SCANS_FILE, index=False)

    _SCAN_TIER_CACHE["ts"] = time.time()
    _SCAN_TIER_CACHE["tier"] = str(row_dict.get("btc_tier", "")).strip().upper() or None
    if str(row_dict.get("scan_source", "")).strip().lower() == "cron":
        _CRON_AGE_CACHE["ts"] = time.time()
        _CRON_AGE_CACHE["age_h"] = 0.0

def update_latest_scan_feed_count(scan_id, feed_count):
    sid_target = str(scan_id or "").strip()
    if not sid_target:
        return
    is_gs, _ = get_storage_status()
    if is_gs:
        try:
            ws_s = _open_scans_worksheet()
            headers, data_rows = _ensure_headers(ws_s, SCAN_COLS)
            sid_idx = headers.index("scan_id")
            fc_idx = headers.index("feed_rows_count")
            fc_let = _col_letter(fc_idx + 1)
            for row_num, s_row in enumerate(data_rows, start=2):
                if len(s_row) > sid_idx and str(s_row[sid_idx]).strip() == sid_target:
                    _gsheet_retry(lambda rn=row_num: ws_s.update(range_name=f"{fc_let}{rn}", values=[[str(feed_count)]], value_input_option="RAW"))
                    break
        except Exception:
            pass
    else:
        sdf = load_scans()
        if not sdf.empty and "scan_id" in sdf.columns:
            mask = sdf["scan_id"].astype(str).str.strip() == sid_target
            if mask.any():
                sdf.loc[mask, "feed_rows_count"] = str(feed_count)
                sdf.to_csv(SCANS_FILE, index=False)

def _overwrite_small_tab(tab_name, cols_list, rows_dicts, local_file):
    is_gs, _ = get_storage_status()
    matrix = [cols_list]
    for rd in rows_dicts:
        matrix.append([str(rd.get(c, "")) for c in cols_list])

    if is_gs:
        ws = _open_named_worksheet(tab_name, cols_list, default_rows=max(50, len(matrix) + 10))
        _gsheet_retry(lambda: ws.clear())
        end_let = _col_letter(len(cols_list))
        _gsheet_retry(lambda: ws.update(range_name=f"A1:{end_let}{len(matrix)}", values=matrix, value_input_option="RAW"))
    else:
        df_out = pd.DataFrame(rows_dicts, columns=cols_list) if rows_dicts else pd.DataFrame(columns=cols_list)
        df_out.to_csv(local_file, index=False)
def write_latest_feed_tab(feed_rows):
    _overwrite_small_tab("latest_feed", LATEST_FEED_COLS, feed_rows, LATEST_FEED_FILE)
    _FEED_CACHE["ts"] = 0.0
    _FEED_CACHE["df"] = None

def write_category_stats_tab(stats_rows):
    _overwrite_small_tab("category_stats", CAT_STATS_COLS, stats_rows, CAT_STATS_FILE)
    _STATS_CACHE["ts"] = 0.0
    _STATS_CACHE["df"] = None

def _load_small_tab_cached(tab_name, cols_list, local_file, cache_obj, force_refresh=False):
    now_s = time.time()
    if not force_refresh and cache_obj["df"] is not None and (now_s - cache_obj["ts"]) < READ_CACHE_TTL:
        return cache_obj["df"].copy()

    is_gs, _ = get_storage_status()
    if is_gs:
        try:
            ws = _open_named_worksheet(tab_name, cols_list, default_rows=50)
            vals = _gsheet_retry(lambda: ws.get_all_values())
            if len(vals) <= 1:
                res_df = pd.DataFrame(columns=cols_list)
            else:
                headers = [str(h).strip() for h in vals[0]]
                hlen = len(headers)
                padded = [(r + [""] * (hlen - len(r)))[:hlen] for r in vals[1:]]
                raw = pd.DataFrame(padded, columns=headers)
                for c in cols_list:
                    if c not in raw.columns:
                        raw[c] = ""
                res_df = raw[cols_list].copy()
        except Exception:
            res_df = pd.DataFrame(columns=cols_list)
    else:
        if os.path.exists(local_file):
            try:
                res_df = pd.read_csv(local_file, dtype=str, keep_default_na=False)
            except Exception:
                res_df = pd.DataFrame(columns=cols_list)
        else:
            res_df = pd.DataFrame(columns=cols_list)

    cache_obj["ts"] = now_s
    cache_obj["df"] = res_df
    return res_df.copy()

def load_latest_feed(force_refresh=False):
    return _load_small_tab_cached("latest_feed", LATEST_FEED_COLS, LATEST_FEED_FILE, _FEED_CACHE, force_refresh=force_refresh)

def load_category_stats(force_refresh=False):
    df = _load_small_tab_cached("category_stats", CAT_STATS_COLS, CAT_STATS_FILE, _STATS_CACHE, force_refresh=force_refresh)
    if not df.empty:
        for col in ("avg_t1_r", "avg_t2_r", "avg_ctrl_r", "excess_r", "ci_lower", "ci_upper"):
            if col in df.columns:
                df[col] = df[col].astype(str).replace({"": "evidence insufficient", "nan": "evidence insufficient", "None": "evidence insufficient"})
    return df

def _append_rows_gsheet(new_df):
    ws = _open_worksheet()
    headers, data_rows = _ensure_headers(ws, COLS)
    norm_new = normalize_df(new_df)
    rows_to_append = []
    for _, r in norm_new.iterrows():
        rows_to_append.append([str(r.get(h, "")) for h in headers])

    if not rows_to_append:
        return
    needed_rows = 1 + len(data_rows) + len(rows_to_append)
    if ws.row_count < needed_rows:
        _gsheet_retry(lambda: ws.add_rows(needed_rows - ws.row_count + 50))
    _gsheet_retry(lambda: ws.append_rows(rows_to_append, value_input_option="RAW"))
    _clear_read_cache()

def preview_merge_restore(uploaded_df):
    if uploaded_df is None or uploaded_df.empty:
        return False, "اپ لوڈ کی گئی فائل خالی ہے۔", {}
    missing = REQUIRED_RESTORE_COLS - set(uploaded_df.columns)
    if missing:
        return False, f"غلط فارمیٹ — یہ ضروری کالمز غائب ہیں: {', '.join(sorted(missing))}", {}

    up_norm = normalize_df(uploaded_df)
    up_norm = up_norm[up_norm["id"].astype(str).str.strip() != ""].copy()
    up_norm = up_norm.drop_duplicates(subset=["id"], keep="first")

    curr_df = load(force_refresh=True)
    existing_ids = set(curr_df["id"].astype(str).str.strip()) if not curr_df.empty else set()

    new_mask = ~up_norm["id"].astype(str).str.strip().isin(existing_ids)
    new_df = up_norm[new_mask].copy()

    uploaded_total = len(uploaded_df)
    new_count = len(new_df)
    skipped_count = uploaded_total - new_count

    stats = {
        "current_rows": len(curr_df),
        "uploaded_rows": uploaded_total,
        "new_rows": new_count,
        "skipped_dups": skipped_count,
        "new_df": new_df,
    }
    return True, "OK", stats

def apply_merge_restore(uploaded_df):
    ok, msg, stats = preview_merge_restore(uploaded_df)
    if not ok:
        return False, msg
    new_df = stats["new_df"]
    if new_df.empty:
        return True, f"کوئی نئی قطار شامل نہیں ہوئی (تمام {stats['skipped_dups']} قطاریں پہلے سے موجود تھیں)۔"

    is_gs, _ = get_storage_status()
    if is_gs:
        _append_rows_gsheet(new_df)
    else:
        curr_df = _load_local()
        merged = new_df if curr_df.empty else pd.concat([curr_df, new_df], ignore_index=True)
        _save_local(merged)
    return True, f"کامیابی سے {stats['new_rows']} نئی قطاریں شامل ہو گئیں ({stats['skipped_dups']} ڈپلیکیٹس نظرانداز ہوئیں)۔"

def _find_repairable_btc_tiers(df):
    sdf = load_scans()
    scan_tier_map = {}
    if not sdf.empty and "scan_id" in sdf.columns and "btc_tier" in sdf.columns:
        for _, sr in sdf.iterrows():
            sid = str(sr.get("scan_id", "")).strip()
            st_val = str(sr.get("btc_tier", "")).strip().upper()
            if sid and st_val in VALID_BTC_TIERS:
                scan_tier_map[sid] = st_val

    matches = {}
    unmatched_count = 0
    for i, r in df.iterrows():
        cur_t = str(r.get("btc_tier", "")).strip().upper()
        if cur_t in VALID_BTC_TIERS:
            continue
        sid = str(r.get("scan_id", "")).strip()
        resolved = scan_tier_map.get(sid)
        if resolved:
            matches[i] = resolved
        else:
            unmatched_count += 1
    return matches, unmatched_count

def preview_repair_unknown_btc_tiers():
    df = load(force_refresh=True)
    if df.empty:
        return 0, 0
    matches, unmatched = _find_repairable_btc_tiers(df)
    return len(matches), unmatched

def repair_unknown_btc_tiers():
    df = load(force_refresh=True)
    if df.empty:
        return 0, "No trades found."

    matches, unmatched = _find_repairable_btc_tiers(df)
    if not matches:
        return 0, f"0 rows matched in scans tab ({unmatched} rows remain UNKNOWN)."

    updated_by_id = {}
    for i, resolved in matches.items():
        row_dict = df.loc[i].to_dict()
        row_dict["btc_tier"] = resolved
        df.at[i, "btc_tier"] = resolved
        updated_by_id[str(row_dict["id"]).strip()] = row_dict

    is_gs, _ = get_storage_status()
    if is_gs:
        ws = _open_worksheet()
        headers, sheet_rows = _ensure_headers(ws, COLS)
        id_col_idx = headers.index("id")
        end_col_let = _col_letter(len(headers))
        batch_payload = []
        for row_idx, s_row in enumerate(sheet_rows, start=2):
            row_id = str(s_row[id_col_idx]).strip() if len(s_row) > id_col_idx else ""
            if row_id in updated_by_id:
                upd = updated_by_id[row_id]
                batch_payload.append({
                    "range": f"A{row_idx}:{end_col_let}{row_idx}",
                    "values": [[str(upd.get(h, "")) for h in headers]]
def _build_trade_row(sig, source, capital, fee_pct, override_used, scan_id, now_dt, row_id):
    raw_tier = str(sig.get("btc_tier", "")).strip().upper()
    if raw_tier not in VALID_BTC_TIERS:
        raise ValueError(f"Missing valid btc_tier on signal for {sig.get('symbol')} (got '{raw_tier}')")

    r_hash = str(sig.get("rules_hash", "")).strip()
    if not r_hash:
        try:
            from health_report import get_current_rules_hash
            r_hash = get_current_rules_hash()
        except Exception:
            r_hash = ""

    ov_val = sig.get("override_tag") or ("ON" if override_used else "OFF")
    final_scan_id = str(scan_id or sig.get("scan_id", ""))
    row = {c: "" for c in COLS}
    row.update({
        "id": row_id,
        "symbol": str(sig["symbol"]).strip(), "exchange": str(sig["exchange"]),
        "source": str(source).strip(), "model_version": str(sig.get("model_version", MODEL_VERSION)),
        "eval_version": "",
        "rules_hash": r_hash,
        "scan_id": final_scan_id,
def _build_trade_row(sig, source, capital, fee_pct, override_used, scan_id, now_dt, row_id):
    raw_tier = str(sig.get("btc_tier", "")).strip().upper()
    if raw_tier not in VALID_BTC_TIERS:
        raise ValueError(f"Missing valid btc_tier on signal for {sig.get('symbol')} (got '{raw_tier}')")

    ov_val = sig.get("override_tag") or ("ON" if override_used else "OFF")
    final_scan_id = str(scan_id or sig.get("scan_id", ""))
    row = {c: "" for c in COLS}
    row.update({
        "id": row_id,
        "symbol": str(sig["symbol"]).strip(), "exchange": str(sig["exchange"]),
        "source": str(source).strip(), "model_version": str(sig.get("model_version", MODEL_VERSION)),
        "eval_version": "",
        "scan_id": final_scan_id,
        "opened_at": now_dt.isoformat(),
        "entry": str(sig["entry"]), "sl": str(sig["sl"]),
        "t1": str(sig["t1"]), "t2": str(sig["t2"]),
        "exit_target": "BOTH", "est_hours": str(sig["est_hours"]),
        "est_hours_alt": str(sig.get("est_hours_alt", sig["est_hours"])),
        "score_n": str(sig["score_n"]), "score_pts": str(sig["score_pts"]),
        "tier": str(sig.get("tier", f"{sig['score_n']}/5")),
        "btc_state": str(sig.get("btc_state", "UNKNOWN")),
        "btc_tier": raw_tier,
        "override": str(ov_val),
        "vol_ratio": str(sig.get("vol_ratio", "")),
        "vol_ratio_1h": str(sig.get("vol_ratio_1h", "")),
        "vol_pct_1h": str(sig.get("vol_pct_1h", "")),
        "passed_filters": str(sig.get("passed_filters", "")),
        "filter_reason": str(sig.get("filter_reason", "")),
        "flags": str(sig.get("flags", "")),
        "rsi_15m": str(sig.get("rsi_15m", "")),
        "rsi_15m_slope3": str(sig.get("rsi_15m_slope3", "")),
        "rsi_1h": str(sig.get("rsi_1h", "")),
        "ema20_dist_15m_pct": str(sig.get("ema20_dist_15m_pct", "")),
        "chg_24h_pct": str(sig.get("chg_24h_pct", "")),
        "hi24_dist_pct": str(sig.get("hi24_dist_pct", "")),
        "candles_since_rsi65_cross": str(sig.get("candles_since_rsi65_cross", "")),
        "adx_1h": str(sig.get("adx_1h", "")),
        "atr1h_pct": str(sig.get("atr1h_pct", "")),
        "candles_used": "0", "last_candle_time": "",
        "capital": str(capital), "fee_pct": str(fee_pct), "status": "OPEN",
    })
    return row

def add_trade(sig, capital, fee_pct, override_used=False, source="main", scan_id=""):
    df = load()
    if ((df["symbol"] == sig["symbol"]) & (df["status"] == "OPEN") & (df["source"] == source)).any():
        return False, "اس کوائن کا پریکٹس ٹریڈ پہلے سے کھلا ہے۔"

    now_dt = now_utc()
    recent = df[(df["symbol"] == sig["symbol"]) & (df["source"] == source)]
    for _, r in recent.iterrows():
        try:
            if (now_dt - datetime.fromisoformat(r["opened_at"])).total_seconds() < 14400:
                return False, "Duplicate within 4h"
        except Exception:
            pass

    row_id = f"{sig['symbol']}-{source}-{int(time.time())}"
    row = _build_trade_row(sig, source, capital, fee_pct, override_used, scan_id, now_dt, row_id)
    new_df = pd.DataFrame([row])

    is_gs, _ = get_storage_status()
    if is_gs:
        _append_rows_gsheet(new_df)
    else:
        merged = new_df if df.empty else pd.concat([df, new_df], ignore_index=True)
        _save_local(merged)
    return True, "پریکٹس ٹریڈ شروع ہو گیا ہے۔"

def add_trades_batch_detailed(items, capital, fee_pct, override_used=False, scan_id=""):
    stats = {
        "logged_total": 0,
        "skipped_invalid": 0,
        "skipped_cooldown": 0,
        "skipped_details": [],
        "by_source": {"actionable": 0, "shadow": 0, "CTRL": 0, "feed": 0, "feed_old": 0, "feed_rest": 0},
    }
    if not items:
        return stats

    df = load()
    now_dt = now_utc()
    existing_open = {}
    recent_pairs = {}

    if not df.empty:
        for _, r in df.iterrows():
            sym = str(r.get("symbol", "")).strip()
            src = str(r.get("source", "")).strip()
            otag = _extract_order_tag(r.get("flags", "")) if src == "feed" else ""
            key = (sym, src, otag)
            info_str = f"source={src},{otag or 'none'},opened_at={r.get('opened_at', '')}"
            if str(r.get("status", "")).strip() == "OPEN":
                existing_open[key] = info_str
            try:
                if (now_dt - datetime.fromisoformat(str(r.get("opened_at", "")))).total_seconds() < 14400:
                    recent_pairs[key] = info_str
            except Exception:
                pass

    new_rows = []
    base_ts = int(time.time())
    for idx, (sig, source) in enumerate(items):
        sym = str(sig.get("symbol", "")).strip()
        src = str(source).strip()
        otag = _extract_order_tag(sig.get("flags", "")) if src == "feed" else ""
        key = (sym, src, otag)
        if key in existing_open or key in recent_pairs:
            stats["skipped_cooldown"] += 1
            blocker = existing_open.get(key) or recent_pairs.get(key) or "unknown"
            stats["skipped_details"].append(f"{sym}({src}): blocked by [{blocker}]")
            continue
        row_id = f"{sym}-{src}-{base_ts}-{idx}"
        try:
            built = _build_trade_row(sig, src, capital, fee_pct, override_used, scan_id, now_dt, row_id)
        except ValueError as ve:
            stats["skipped_invalid"] += 1
            print(f"Skipping invalid trade row ({sym}/{src}): {ve}")
            continue
        existing_open[key] = f"source={src},{otag or 'none'},opened_at={now_dt.isoformat()}"
        recent_pairs[key] = existing_open[key]
        new_rows.append(built)

        bucket_key = "actionable" if src in ("auto", "MOM", "MOM2", "main") else src
        if bucket_key in stats["by_source"]:
            stats["by_source"][bucket_key] += 1
        else:
            stats["by_source"][bucket_key] = 1

    if not new_rows:
        return stats

    new_df = pd.DataFrame(new_rows)
    is_gs, _ = get_storage_status()
    if is_gs:
        _append_rows_gsheet(new_df)
    else:
        merged = new_df if df.empty else pd.concat([df, new_df], ignore_index=True)
        _save_local(merged)

    stats["logged_total"] = len(new_rows)
    return stats

def add_trades_batch(items, capital, fee_pct, override_used=False, scan_id=""):
    st_res = add_trades_batch_detailed(items, capital, fee_pct, override_used=override_used, scan_id=scan_id)
    return st_res["logged_total"], st_res["skipped_invalid"]
def refresh_open_trades(source_filter=None):
    is_gs, _ = get_storage_status()
    df = load(force_refresh=True)
    done, errors = 0, []
    mask = (df["status"] == "OPEN") if not source_filter else ((df["status"] == "OPEN") & (df["source"] == source_filter))
    open_rows = df[mask]
    if open_rows.empty:
        return 0, []

    earliest_by_pair = {}
    for _, r in open_rows.iterrows():
        pair = (r["symbol"], r["exchange"])
        try:
            op_dt = datetime.fromisoformat(r["opened_at"])
        except Exception:
            continue
        if pair not in earliest_by_pair or op_dt < earliest_by_pair[pair]:
            earliest_by_pair[pair] = op_dt

    candles_cache = {}
    fetch_errors = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(fetch_candles, sym, exch, dt): (sym, exch) for (sym, exch), dt in earliest_by_pair.items()}
        for f in as_completed(futs):
            pair = futs[f]
            try:
                candles_cache[pair] = f.result()
            except Exception as e:
                fetch_errors[pair] = str(e)

    eval_now = now_utc()
    no_candle_syms = set()
    updated_by_id = {}

    for i, r in open_rows.iterrows():
        pair = (r["symbol"], r["exchange"])
        if pair in fetch_errors:
            errors.append(f"{r['symbol']}: {fetch_errors[pair]}")
            continue
        try:
            candles = candles_cache.get(pair, [])
            res = evaluate(r.to_dict(), candles, eval_now)
            if res.get("candles_used", 0) == 0 and r["symbol"] not in no_candle_syms:
                no_candle_syms.add(r["symbol"])
                errors.append(f"{r['symbol']}: ابھی تک کوئی نئی کینڈل موصول نہیں ہوئی۔")
            row_dict = r.to_dict()
            for k, v in res.items():
                val_s = str(v) if v != "" else ""
                df.at[i, k] = val_s
                row_dict[k] = val_s
            updated_by_id[str(r["id"]).strip()] = row_dict
            done += 1
        except Exception as e:
            errors.append(f"{r['symbol']}: {e}")

    if not updated_by_id:
        return done, errors

    if is_gs:
        ws = _open_worksheet()
        headers, sheet_rows = _ensure_headers(ws, COLS)
        id_col_idx = headers.index("id")
        end_col_let = _col_letter(len(headers))
        batch_payload = []
        for row_idx, s_row in enumerate(sheet_rows, start=2):
            row_id = str(s_row[id_col_idx]).strip() if len(s_row) > id_col_idx else ""
            if row_id in updated_by_id:
                upd = updated_by_id[row_id]
                batch_payload.append({
                    "range": f"A{row_idx}:{end_col_let}{row_idx}",
                    "values": [[str(upd.get(h, "")) for h in headers]]
                })
        if batch_payload:
            _gsheet_retry(lambda: ws.batch_update(batch_payload, value_input_option="RAW"))
        _clear_read_cache()
    else:
        _save_local(df)

    return done, errors

def load_with_archives(include_archives=False):
    base_df = load()
    if not include_archives:
        return base_df

    is_gs, _ = get_storage_status()
    if not is_gs:
        return base_df

    sh = _open_spreadsheet()
    if sh is None:
        return base_df

    frames = [base_df]
    try:
        worksheets = _gsheet_retry(lambda: sh.worksheets())
        for ws in worksheets:
            if str(ws.title).startswith("archive_"):
                vals = _gsheet_retry(lambda w=ws: w.get_all_values())
                if len(vals) > 1:
                    headers = [str(h).strip() for h in vals[0]]
                    hlen = len(headers)
                    padded = [(r + [""] * (hlen - len(r)))[:hlen] for r in vals[1:]]
                    frames.append(normalize_df(pd.DataFrame(padded, columns=headers)))
    except Exception:
        pass

    if len(frames) == 1:
        return base_df
    combined = pd.concat(frames, ignore_index=True)
    return combined.drop_duplicates(subset=["id"], keep="first")

def _collect_archivable_rows(df, keep_days=7):
    now_dt = now_utc()
    cutoff = now_dt - pd.Timedelta(days=keep_days)
    by_week = {}
    for _, r in df.iterrows():
        st_val = str(r.get("status", "")).strip()
        if st_val not in ("TP", "BE", "SL", "EXPIRED"):
            continue
        ts_str = str(r.get("closed_at") or r.get("opened_at") or "").strip()
        try:
            dt = datetime.fromisoformat(ts_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if dt < cutoff:
            iso_y, iso_w, _ = dt.isocalendar()
            tab_name = f"archive_{iso_y}_W{iso_w:02d}"
            by_week.setdefault(tab_name, []).append(r.to_dict())
    return by_week

def preview_archive_dry_run(keep_days=7):
    df = load(force_refresh=True)
    if df.empty:
        return 0, {}
    by_week = _collect_archivable_rows(df, keep_days=keep_days)
    summary = {tab: len(rows) for tab, rows in sorted(by_week.items())}
    return sum(summary.values()), summary

def copy_closed_to_archive_tabs(keep_days=7):
    is_gs, _ = get_storage_status()
    if not is_gs:
        return False, "Google Sheets فعال نہیں ہے۔"
    df = load(force_refresh=True)
    by_week = _collect_archivable_rows(df, keep_days=keep_days)
    if not by_week:
        return True, "7 دن سے پرانی کوئی بند ٹریڈ موجود نہیں۔"

    sh = _open_spreadsheet()
    copied_total = 0
    for tab_name, rows_list in by_week.items():
        try:
            ws_arch = _gsheet_retry(lambda t=tab_name: sh.worksheet(t))
        except Exception:
            ws_arch = _gsheet_retry(lambda t=tab_name: sh.add_worksheet(title=t, rows=500, cols=len(COLS)))
        headers, data_rows = _ensure_headers(ws_arch, COLS)
        existing_arch_ids = set()
        if "id" in headers:
            id_i = headers.index("id")
            existing_arch_ids = {str(sr[id_i]).strip() for sr in data_rows if len(sr) > id_i}
        new_vals = [
            [str(rd.get(h, "")) for h in headers]
            for rd in rows_list
            if str(rd.get("id", "")).strip() not in existing_arch_ids
        ]
        if new_vals:
            needed = 1 + len(data_rows) + len(new_vals)
            if ws_arch.row_count < needed:
                _gsheet_retry(lambda w=ws_arch, n=needed: w.add_rows(n - w.row_count + 50))
            _gsheet_retry(lambda w=ws_arch, v=new_vals: w.append_rows(v, value_input_option="RAW"))
            copied_total += len(new_vals)

    return True, f"{copied_total} قطاریں متعلقہ archive_YYYY_WW ٹیبز میں محفوظ ہو گئیں (مرکزی شیٹ سے ابھی کچھ حذف نہیں ہوا)۔"

def remove_already_archived_from_main(keep_days=7):
    is_gs, _ = get_storage_status()
    if not is_gs:
        return False, "Google Sheets فعال نہیں ہے۔"
    df = load(force_refresh=True)
    by_week = _collect_archivable_rows(df, keep_days=keep_days)
    if not by_week:
        return True, "حذف کرنے کے لیے کوئی پرانی بند قطار موجود نہیں۔"

    sh = _open_spreadsheet()
    verified_archived_ids = set()
    for tab_name in by_week.keys():
        try:
            ws_arch = _gsheet_retry(lambda t=tab_name: sh.worksheet(t))
            a_vals = _gsheet_retry(lambda w=ws_arch: w.get_all_values())
            if len(a_vals) > 1 and "id" in a_vals[0]:
                id_i = a_vals[0].index("id")
                for sr in a_vals[1:]:
                    if len(sr) > id_i and str(sr[id_i]).strip():
                        verified_archived_ids.add(str(sr[id_i]).strip())
        except Exception:
            pass

    if not verified_archived_ids:
        return False, "پہلے 'Copy to Archive Tabs' چلائیں—ابھی آرکائیو ٹیبز میں قطاریں تصدیق شدہ نہیں ہیں۔"

    ws_main = _open_worksheet()
    m_headers, m_rows = _ensure_headers(ws_main, COLS)
    id_col = m_headers.index("id")
    del_indices = []
    for idx_1based, s_row in enumerate(m_rows, start=2):
        rid = str(s_row[id_col]).strip() if len(s_row) > id_col else ""
        if rid in verified_archived_ids:
            del_indices.append(idx_1based)

    for r_idx in reversed(del_indices):
        _gsheet_retry(lambda ri=r_idx: ws_main.delete_rows(ri))

    _clear_read_cache()
    return True, f"تصدیق شدہ {len(del_indices)} آرکائیو قطاریں مرکزی شیٹ سے ہٹا دی گئیں۔"
