import os
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
from paper_engine import fetch_candles, evaluate
from engine import MODEL_VERSION

FILE = "paper_trades.csv"
COLS = [
    "id", "symbol", "exchange", "source", "model_version", "eval_version", "scan_id",
    "opened_at", "entry", "sl", "t1", "t2", "exit_target", "est_hours", "est_hours_alt",
    "score_n", "score_pts", "tier", "btc_state", "override",
    "vol_ratio", "vol_ratio_1h", "vol_pct_1h",
    "passed_filters", "filter_reason", "flags", "rsi_15m", "adx_1h", "atr1h_pct",
    "candles_used", "last_candle_time",
    "capital", "fee_pct", "status", "closed_at", "exit_price", "hit_hours",
    "pnl_pct", "pnl_usdt", "runup_pct", "drawdown_pct", "time_verdict",
    "t1_status", "t1_pnl_pct", "t1_pnl_usdt", "t1_hit_h", "t1_verdict",
    "t2_status", "t2_pnl_pct", "t2_pnl_usdt", "t2_hit_h", "t2_verdict"
]

REQUIRED_RESTORE_COLS = {"id", "symbol", "exchange", "opened_at", "entry", "sl", "t1", "status"}

def now_utc():
    return datetime.now(timezone.utc)

def normalize_df(df):
    for c in COLS:
        if c not in df.columns:
            df[c] = ""
    df = df[COLS].copy()
    df["source"] = df["source"].replace("", "legacy")
    df["model_version"] = df["model_version"].replace("", "v1-live-candle")
    df["override"] = df["override"].replace("", "OFF")
    df["btc_state"] = df["btc_state"].replace("", "UNKNOWN")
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

def load():
    if os.path.exists(FILE):
        try:
            df = pd.read_csv(FILE, dtype=str, keep_default_na=False)
            return normalize_df(df)
        except Exception:
            pass
    return pd.DataFrame(columns=COLS)

def save(df):
    df = normalize_df(df)
    df.to_csv(FILE, index=False)

def preview_merge_restore(uploaded_df):
    if uploaded_df is None or uploaded_df.empty:
        return False, "اپ لوڈ کی گئی فائل خالی ہے۔", {}
    missing = REQUIRED_RESTORE_COLS - set(uploaded_df.columns)
    if missing:
        return False, f"غلط فارمیٹ — یہ ضروری کالمز غائب ہیں: {', '.join(sorted(missing))}", {}

    up_norm = normalize_df(uploaded_df)
    up_norm = up_norm[up_norm["id"].astype(str).str.strip() != ""].copy()
    up_norm = up_norm.drop_duplicates(subset=["id"], keep="first")

    curr_df = load()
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
    curr_df = load()
    new_df = stats["new_df"]
    if new_df.empty:
        return True, f"کوئی نئی قطار شامل نہیں ہوئی (تمام {stats['skipped_dups']} قطاریں پہلے سے موجود تھیں)۔"
    merged = new_df if curr_df.empty else pd.concat([curr_df, new_df], ignore_index=True)
    save(merged)
    return True, f"کامیابی سے {stats['new_rows']} نئی قطاریں شامل ہو گئیں ({stats['skipped_dups']} ڈپلیکیٹس نظرانداز ہوئیں)۔"

def add_trade(sig, capital, fee_pct, override_used=False, source="main", scan_id=""):
    df = load()
    if ((df["symbol"] == sig["symbol"]) & (df["status"] == "OPEN") & (df["source"] == source)).any():
        return False, "اس کوائن کا پریکٹس ٹریڈ پہلے سے کھلا ہے۔"

    recent = df[(df["symbol"] == sig["symbol"]) & (df["source"] == source)]
    for _, r in recent.iterrows():
        try:
            if (now_utc() - datetime.fromisoformat(r["opened_at"])).total_seconds() < 14400:
                return False, "Duplicate within 4h"
        except Exception:
            pass

    ov_val = sig.get("override_tag")
    if not ov_val:
        ov_val = "ON" if override_used else "OFF"

    final_scan_id = str(scan_id or sig.get("scan_id", ""))

    row = {c: "" for c in COLS}
    row.update({
        "id": f"{sig['symbol']}-{source}-{int(time.time())}",
        "symbol": str(sig["symbol"]), "exchange": str(sig["exchange"]),
        "source": str(source), "model_version": str(sig.get("model_version", MODEL_VERSION)),
        "eval_version": "",
        "scan_id": final_scan_id,
        "opened_at": now_utc().isoformat(),
        "entry": str(sig["entry"]), "sl": str(sig["sl"]),
        "t1": str(sig["t1"]), "t2": str(sig["t2"]),
        "exit_target": "BOTH", "est_hours": str(sig["est_hours"]),
        "est_hours_alt": str(sig.get("est_hours_alt", sig["est_hours"])),
        "score_n": str(sig["score_n"]), "score_pts": str(sig["score_pts"]),
        "tier": str(sig.get("tier", f"{sig['score_n']}/5")),
        "btc_state": str(sig.get("btc_state", "UNKNOWN")),
        "override": str(ov_val),
        "vol_ratio": str(sig.get("vol_ratio", "")),
        "vol_ratio_1h": str(sig.get("vol_ratio_1h", "")),
        "vol_pct_1h": str(sig.get("vol_pct_1h", "")),
        "passed_filters": str(sig.get("passed_filters", "")),
        "filter_reason": str(sig.get("filter_reason", "")),
        "flags": str(sig.get("flags", "")),
        "rsi_15m": str(sig.get("rsi_15m", "")),
        "adx_1h": str(sig.get("adx_1h", "")),
        "atr1h_pct": str(sig.get("atr1h_pct", "")),
        "candles_used": "0", "last_candle_time": "",
        "capital": str(capital), "fee_pct": str(fee_pct), "status": "OPEN",
    })
    new = pd.DataFrame([row])
    df = new if df.empty else pd.concat([df, new], ignore_index=True)
    save(df)
    return True, "پریکٹس ٹریڈ شروع ہو گیا ہے۔"

def refresh_open_trades(source_filter=None):
    df = load()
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
            for k, v in res.items():
                df.at[i, k] = str(v) if v != "" else ""
            done += 1
        except Exception as e:
            errors.append(f"{r['symbol']}: {e}")

    save(df)
    return done, errors
