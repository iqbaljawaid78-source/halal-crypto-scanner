import requests
from datetime import datetime, timedelta, timezone

UA = {"User-Agent": "Mozilla/5.0"}
STEP = timedelta(minutes=5)

def _kline_req(symbol, exchange, interval, start_ms=None, limit=1000):
    ex = exchange.lower()
    if "kucoin" in ex:
        m = {"5m": "5min", "1h": "1hour"}
        url = "https://api." + "kucoin.com" + "/api/v1/market/candles"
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
        url = ("https://api." + "mexc.com" + "/api/v3/klines" if "mexc" in ex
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

def _sim_single(entry, sl, tp, fee, cap, est_h, opened, deadline, candles, now, slip_pct):
    hi = lo = last = entry
    status, exit_p, end_t = "OPEN", None, None
    used_count = 0
    last_c_time = ""

    for c in candles:
        if c["t"] < opened:
            continue
        if c["t"] >= deadline:
            break
        used_count += 1
        last_c_time = c["t"].strftime("%H:%M UTC")
        hi, lo, last = max(hi, c["h"]), min(lo, c["l"]), c["c"]
        if c["l"] <= sl:
            status, exit_p, end_t = "SL", sl * (1 - slip_pct / 100), c["t"] + STEP
            break
        if c["h"] >= tp:
            status, exit_p, end_t = "TP", tp, c["t"] + STEP
            break

    if status == "OPEN" and now >= deadline:
        if used_count == 0:
            return {
                "status": "NO_DATA", "closed_at": deadline.isoformat(),
                "exit_price": "", "hit_hours": "",
                "pnl_pct": "", "pnl_usdt": "",
                "runup_pct": "", "drawdown_pct": "",
                "time_verdict": "No Data",
                "candles_used": 0, "last_candle_time": ""
            }
        status, exit_p, end_t = "EXPIRED", last, deadline

    px = exit_p if exit_p is not None else last
    net = (px / entry - 1) * 100 - fee
    hit_h, verdict = "", ""
    if end_t:
        hit_h = round((end_t - opened).total_seconds() / 3600, 2)
        if status in ("TP", "SL"):
            ratio = hit_h / est_h if est_h > 0 else 1.0
            verdict = (f"{ratio:.1f}x ✅ within" if ratio <= 1 else
                       f"{ratio:.1f}x ⚠️ late" if ratio <= 2 else
                       f"{ratio:.1f}x 🐢 very late")
    return {
        "status": status, "closed_at": end_t.isoformat() if end_t else "",
        "exit_price": px, "hit_hours": hit_h,
        "pnl_pct": round(net, 3), "pnl_usdt": round(cap * net / 100, 3),
        "runup_pct": round((hi / entry - 1) * 100, 3),
        "drawdown_pct": round((lo / entry - 1) * 100, 3),
        "time_verdict": verdict,
        "candles_used": used_count,
        "last_candle_time": last_c_time
    }

def evaluate(tr, candles, now, expiry_mult=3.0, min_hold_h=4.0, slip_pct=0.05):
    entry, sl = float(tr["entry"]), float(tr["sl"])
    t1 = float(tr["t1"])
    t2 = float(tr["t2"]) if tr.get("t2") else t1
    fee, cap = float(tr["fee_pct"]), float(tr["capital"])
    est_h = float(tr["est_hours"] or 2)
    opened = datetime.fromisoformat(tr["opened_at"])
    deadline = opened + timedelta(hours=max(est_h * expiry_mult, min_hold_h))

    r1 = _sim_single(entry, sl, t1, fee, cap, est_h * 0.7, opened, deadline, candles, now, slip_pct)
    r2 = _sim_single(entry, sl, t2, fee, cap, est_h, opened, deadline, candles, now, slip_pct)

    overall_status = "OPEN" if (r1["status"] == "OPEN" or r2["status"] == "OPEN") else r2["status"]
    return {
        "status": overall_status,
        "closed_at": r2["closed_at"] or r1["closed_at"],
        "exit_price": r2["exit_price"],
        "hit_hours": r2["hit_hours"],
        "pnl_pct": r2["pnl_pct"],
        "pnl_usdt": r2["pnl_usdt"],
        "runup_pct": r2["runup_pct"],
        "drawdown_pct": r2["drawdown_pct"],
        "time_verdict": r2["time_verdict"],
        "candles_used": r2["candles_used"],
        "last_candle_time": r2["last_candle_time"],
        "t1_status": r1["status"], "t1_pnl_pct": r1["pnl_pct"],
        "t1_pnl_usdt": r1["pnl_usdt"], "t1_hit_h": r1["hit_hours"], "t1_verdict": r1["time_verdict"],
        "t2_status": r2["status"], "t2_pnl_pct": r2["pnl_pct"],
        "t2_pnl_usdt": r2["pnl_usdt"], "t2_hit_h": r2["hit_hours"], "t2_verdict": r2["time_verdict"],
    }
