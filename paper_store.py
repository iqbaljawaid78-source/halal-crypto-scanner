import os
import time
from datetime import datetime, timezone
import pandas as pd
from paper_engine import fetch_candles, evaluate

FILE = "paper_trades.csv"
COLS = ["id", "symbol", "exchange", "opened_at", "entry", "sl", "t1", "t2",
        "exit_target", "est_hours", "score_n", "score_pts", "tier", "btc_state",
        "capital", "fee_pct", "status", "closed_at", "exit_price", "hit_hours",
        "pnl_pct", "pnl_usdt", "runup_pct", "drawdown_pct", "time_verdict"]

def now_utc():
    return datetime.now(timezone.utc)

def load():
    if os.path.exists(FILE):
        try:
            df = pd.read_csv(FILE, dtype=str, keep_default_na=False)
            for c in COLS:
                if c not in df.columns:
                    df[c] = ""
            return df[COLS]
        except Exception:
            pass
    return pd.DataFrame(columns=COLS)

def save(df):
    df.to_csv(FILE, index=False)

def add_trade(sig, exit_target, capital, fee_pct):
    df = load()
    if ((df["symbol"] == sig["symbol"]) & (df["status"] == "OPEN")).any():
        return False, f"{sig['symbol']} کا پریکٹس ٹریڈ پہلے سے کھلا ہے۔"
    row = {c: "" for c in COLS}
    row.update({
        "id": f"{sig['symbol']}-{int(time.time())}",
        "symbol": str(sig["symbol"]), "exchange": str(sig["exchange"]),
        "opened_at": now_utc().isoformat(),
        "entry": str(sig["entry"]), "sl": str(sig["sl"]),
        "t1": str(sig["t1"]), "t2": str(sig["t2"]),
        "exit_target": str(exit_target), "est_hours": str(sig["est_hours"]),
        "score_n": str(sig["score_n"]), "score_pts": str(sig["score_pts"]),
        "tier": str(sig.get("tier", "")), "btc_state": str(sig.get("btc_state", "")),
        "capital": str(capital), "fee_pct": str(fee_pct), "status": "OPEN",
    })
    new = pd.DataFrame([row])
    df = new if df.empty else pd.concat([df, new], ignore_index=True)
    save(df)
    return True, "پریکٹس ٹریڈ شروع ہو گیا۔"

def refresh_open_trades():
    df = load()
    done, errors = 0, []
    for i, r in df[df["status"] == "OPEN"].iterrows():
        try:
            opened = datetime.fromisoformat(r["opened_at"])
            candles = fetch_candles(r["symbol"], r["exchange"], opened)
            res = evaluate(r.to_dict(), candles, now_utc())
            for k, v in res.items():
                df.at[i, k] = str(v) if v != "" else ""
            done += 1
        except Exception as e:
            errors.append(f"{r['symbol']}: {e}")
    save(df)
    return done, errors
