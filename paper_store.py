import os
import time
from datetime import datetime, timezone
import pandas as pd
from paper_engine import fetch_candles, evaluate
from engine import MODEL_VERSION

FILE = "paper_trades.csv"
COLS = [
    "id", "symbol", "exchange", "source", "model_version", "eval_version", "scan_id",
    "opened_at", "entry", "sl", "t1", "t2", "exit_target", "est_hours", "est_hours_alt",
    "score_n", "score_pts", "tier", "btc_state", "override", "vol_ratio",
    "passed_filters", "filter_reason", "flags", "rsi_15m", "adx_1h", "atr1h_pct",
    "candles_used", "last_candle_time",
    "capital", "fee_pct", "status", "closed_at", "exit_price", "hit_hours",
    "pnl_pct", "pnl_usdt", "runup_pct", "drawdown_pct", "time_verdict",
    "t1_status", "t1_pnl_pct", "t1_pnl_usdt", "t1_hit_h", "t1_verdict",
    "t2_status", "t2_pnl_pct", "t2_pnl_usdt", "t2_hit_h", "t2_verdict"
]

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

def add_trade(sig, capital, fee_pct, override_used=False, source="main", scan_id=""):
    df = load()
    if ((df["symbol"] == sig["symbol"]) & (df["status"] == "OPEN") & (df["source"] == source)).any():
        return False, "اس کوائن کا پریکٹس ٹریڈ پہلے سے کھلا ہے۔"

    # ہر سورس کے لیے فی کوائن 4 گھنٹے (14400 سیکنڈ) میں زیادہ سے زیادہ 1 نیا ٹریڈ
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
    for i, r in df[mask].iterrows():
        try:
            opened = datetime.fromisoformat(r["opened_at"])
            candles = fetch_candles(r["symbol"], r["exchange"], opened)
            res = evaluate(r.to_dict(), candles, now_utc())
            if res.get("candles_used", 0) == 0:
                errors.append(f"{r['symbol']}: ابھی تک کوئی نئی کینڈل موصول نہیں ہوئی۔")
            for k, v in res.items():
                df.at[i, k] = str(v) if v != "" else ""
            done += 1
        except Exception as e:
            errors.append(f"{r['symbol']}: {e}")
    save(df)
    return done, errors

