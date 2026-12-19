import requests
from datetime import datetime, timedelta, timezone

UA = {"User-Agent": "Mozilla/5.0"}
STEP = timedelta(minutes=5)
EVAL_VERSION = "v3-be"

def _kline_req(symbol, exchange, interval, start_ms=None, limit=1000):
    ex = exchange.lower()
    if "kucoin" in ex:
        m = {"5m": "5min", "1h": "1hour"}
        url = "https://api." + "kucoin" + ".com/api/v1/market/candles"
        params = {"type": m.get(interval, "5min"), "symbol": f"{symbol}-USDT"}
        if start_ms:
            params["startAt"] = int(start_ms / 1000)
            params["endAt"] = int(datetime.now(timezone.utc).timestamp())
        r = requests.get(url, params=params, headers=UA, timeout=10)
        raw = r.json().get("data", []) if r.status_code == 200 else []
        out = [{"t": datetime.fromtimestamp(int(k[0]), timezone.utc),
                "o": float(k[1]), "c": float(k[2]), "h": float(k[3]), "l": float(k[4])} for k in raw]
    else:
        m = {"5m": "5m", "1h": "60m" if "mexc" in ex else "1h"}
        url = ("https://api." + "mexc" + ".com/api/v3/klines" if "mexc" in ex
               else "https://data-api." + "binance.vision" + "/api/v3/klines")
        params = {"symbol": f"{symbol}USDT", "interval": m.get(interval, interval), "limit": limit}
        if start_ms:
            params["startTime"] = int(start_ms)
        r = requests.get(url, params=params, headers=UA, timeout=10)
        raw = r.json() if (r.status_code == 200 and isinstance(r.json(), list)) else []
        out = [{"t": datetime.fromtimestamp(k[0] / 1000, timezone.utc),
                "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4])} for k in raw]
    out.sort(key=lambda x: x["t"])
    return r.url, r.status_code, out

def fetch_candles(symbol, exchange, start_dt):
    _, _, out = _kline_req(symbol, exchange, "5m", int(start_dt.timestamp() * 1000), 1000)
    return out

def diagnose_symbol(symbol, exchange):
    res = {}
    for iv, lim in [("5m", 20), ("1h", 5)]:
        try:
            url, code, out = _kline_req(symbol, exchange, iv, None, lim)
            last_t = out[-1]["t"].strftime("%Y-%m-%d %H:%M UTC") if out else "None"
            res[iv] = {"url": url, "status": code, "count": len(out), "last_time": last_t}
        except Exception as e:
            res[iv] = {"url": "Error", "status": str(e), "count": 0, "last_time": "None"}
    return res

def _format_verdict(status, end_t, opened, est_h):
    if not end_t:
        return "", ""
    hit_h = round((end_t - opened).total_seconds() / 3600, 2)
    verdict = ""
    if status in ("TP", "SL", "BE"):
        ratio = hit_h / est_h if est_h > 0 else 1.0
        verdict = (f"{ratio:.1f}x ✅ within" if ratio <= 1 else
                   f"{ratio:.1f}x ⚠️ late" if ratio <= 2 else
                   f"{ratio:.1f}x 🐢 very late")
    return hit_h, verdict

def evaluate(tr, candles, now, expiry_mult=3.0, min_hold_h=4.0, slip_pct=0.05):
    entry, orig_sl = float(tr["entry"]), float(tr["sl"])
    t1 = float(tr["t1"])
    t2 = float(tr["t2"]) if tr.get("t2") else t1
    fee, cap = float(tr["fee_pct"]), float(tr["capital"])
    est_h = float(tr["est_hours"] or 2)
    opened = datetime.fromisoformat(tr["opened_at"])
    deadline = opened + timedelta(hours=max(est_h * expiry_mult, min_hold_h))

    be_sl = entry * (1 + (fee / 100.0))
    active_sl = orig_sl
    be_armed = False

    hi = lo = last = entry
    used_count = 0
    last_c_time = ""

    t1_status, t1_exit_p, t1_end_t = "OPEN", None, None
    t2_status, t2_exit_p, t2_end_t = "OPEN", None, None

    for c in candles:
        if c["t"] < opened:
            continue
        if c["t"] >= deadline:
            break
        used_count += 1
        last_c_time = c["t"].strftime("%H:%M UTC")
        hi, lo, last = max(hi, c["h"]), min(lo, c["l"]), c["c"]

        # 1. پہلے موجودہ فعال اسٹاپ لاس چیک کریں (اگر T1 ابھی تک نہیں لگا تو SL)
        if c["l"] <= active_sl:
            exec_sl = active_sl * (1 - slip_pct / 100.0)
            exit_lbl = "BE" if be_armed else "SL"
            if t1_status == "OPEN":
                t1_status, t1_exit_p, t1_end_t = exit_lbl, exec_sl, c["t"] + STEP
            if t2_status == "OPEN":
                t2_status, t2_exit_p, t2_end_t = exit_lbl, exec_sl, c["t"] + STEP
            break

        # 2. T1 ٹارگٹ چیک کریں؛ ہٹ ہوتے ہی بریک ایون فعال کریں اور اسی کینڈل پر بھی چیک کریں
        if t1_status == "OPEN" and c["h"] >= t1:
            t1_status, t1_exit_p, t1_end_t = "TP", t1, c["t"] + STEP
            if t2 > t1:
                active_sl = max(active_sl, be_sl)
                be_armed = True
                # اسی کینڈل میں واپس بریک ایون لیول ٹچ ہونے کا قدامت پسند (Conservative) چیک
                if c["l"] <= active_sl:
                    exec_sl = active_sl * (1 - slip_pct / 100.0)
                    t2_status, t2_exit_p, t2_end_t = "BE", exec_sl, c["t"] + STEP
                    break

        # 3. T2 ٹارگٹ چیک کریں
        if t2_status == "OPEN" and c["h"] >= t2:
            t2_status, t2_exit_p, t2_end_t = "TP", t2, c["t"] + STEP
            break

    if (t1_status == "OPEN" or t2_status == "OPEN") and now >= deadline:
        if used_count == 0:
            return {
                "eval_version": EVAL_VERSION,
                "status": "NO_DATA", "closed_at": deadline.isoformat(),
                "exit_price": "", "hit_hours": "",
                "pnl_pct": "", "pnl_usdt": "",
                "runup_pct": "", "drawdown_pct": "",
                "time_verdict": "No Data",
                "candles_used": 0, "last_candle_time": "",
                "t1_status": "NO_DATA", "t1_pnl_pct": "",
                "t1_pnl_usdt": "", "t1_hit_h": "", "t1_verdict": "No Data",
                "t2_status": "NO_DATA", "t2_pnl_pct": "",
                "t2_pnl_usdt": "", "t2_hit_h": "", "t2_verdict": "No Data",
            }
        if t1_status == "OPEN":
            t1_status, t1_exit_p, t1_end_t = "EXPIRED", last, deadline
        if t2_status == "OPEN":
            t2_status, t2_exit_p, t2_end_t = "EXPIRED", last, deadline

    px1 = t1_exit_p if t1_exit_p is not None else last
    net1 = round((px1 / entry - 1) * 100 - fee, 3)
    hit_h1, verd1 = _format_verdict(t1_status, t1_end_t, opened, est_h * 0.7)

    px2 = t2_exit_p if t2_exit_p is not None else last
    net2 = round((px2 / entry - 1) * 100 - fee, 3)
    hit_h2, verd2 = _format_verdict(t2_status, t2_end_t, opened, est_h)

    overall_status = "OPEN" if (t1_status == "OPEN" or t2_status == "OPEN") else t2_status

    return {
        "eval_version": EVAL_VERSION,
        "status": overall_status,
        "closed_at": t2_end_t.isoformat() if t2_end_t else (t1_end_t.isoformat() if t1_end_t else ""),
        "exit_price": px2,
        "hit_hours": hit_h2,
        "pnl_pct": net2,
        "pnl_usdt": round(cap * net2 / 100, 3),
        "runup_pct": round((hi / entry - 1) * 100, 3),
        "drawdown_pct": round((lo / entry - 1) * 100, 3),
        "time_verdict": verd2,
        "candles_used": used_count,
        "last_candle_time": last_c_time,
        "t1_status": t1_status, "t1_pnl_pct": net1,
        "t1_pnl_usdt": round(cap * net1 / 100, 3), "t1_hit_h": hit_h1, "t1_verdict": verd1,
        "t2_status": t2_status, "t2_pnl_pct": net2,
        "t2_pnl_usdt": round(cap * net2 / 100, 3), "t2_hit_h": hit_h2, "t2_verdict": verd2,
    }


