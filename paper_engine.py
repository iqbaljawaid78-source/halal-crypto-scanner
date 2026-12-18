import requests
from datetime import datetime, timedelta, timezone

UA = {"User-Agent": "Mozilla/5.0"}
STEP = timedelta(minutes=5)

def fetch_candles(symbol, exchange, start_dt):
    ex = exchange.lower()
    out = []
    if "kucoin" in ex:
        url = "https://api." + "kucoin.com" + "/api/v1/market/candles"
        r = requests.get(
            url,
            params={"type": "5min", "symbol": f"{symbol}-USDT",
                    "startAt": int(start_dt.timestamp()),
                    "endAt": int(datetime.now(timezone.utc).timestamp())},
            headers=UA, timeout=10)
        r.raise_for_status()
        for k in r.json().get("data", []):
            out.append({"t": datetime.fromtimestamp(int(k[0]), timezone.utc),
                        "o": float(k[1]), "c": float(k[2]),
                        "h": float(k[3]), "l": float(k[4])})
    else:
        base = ("https://api." + "mexc.com" + "/api/v3/klines" if "mexc" in ex
                else "https://data-api." + "binance.vision" + "/api/v3/klines")
        r = requests.get(
            base,
            params={"symbol": f"{symbol}USDT", "interval": "5m",
                    "startTime": int(start_dt.timestamp() * 1000), "limit": 1000},
            headers=UA, timeout=10)
        r.raise_for_status()
        for k in r.json():
            out.append({"t": datetime.fromtimestamp(k[0] / 1000, timezone.utc),
                        "o": float(k[1]), "h": float(k[2]),
                        "l": float(k[3]), "c": float(k[4])})
    out.sort(key=lambda x: x["t"])
    return out

def evaluate(tr, candles, now, expiry_mult=3.0, min_hold_h=4.0, slip_pct=0.05):
    entry, sl = float(tr["entry"]), float(tr["sl"])
    tp = float(tr["t1"] if tr["exit_target"] == "T1" else tr["t2"])
    fee, cap = float(tr["fee_pct"]), float(tr["capital"])
    est_h = float(tr["est_hours"] or 2)
    opened = datetime.fromisoformat(tr["opened_at"])
    deadline = opened + timedelta(hours=max(est_h * expiry_mult, min_hold_h))

    hi = lo = last = entry
    status, exit_p, end_t = "OPEN", None, None
    for c in candles:
        if c["t"] < opened:
            continue
        if c["t"] >= deadline:
            break
        hi, lo, last = max(hi, c["h"]), min(lo, c["l"]), c["c"]
        if c["l"] <= sl:
            status, exit_p, end_t = "SL", sl * (1 - slip_pct / 100), c["t"] + STEP
            break
        if c["h"] >= tp:
            status, exit_p, end_t = "TP", tp, c["t"] + STEP
            break
    if status == "OPEN" and now >= deadline:
        status, exit_p, end_t = "EXPIRED", last, deadline

    px = exit_p if exit_p is not None else last
    net = (px / entry - 1) * 100 - fee
    hit_h, verdict = "", ""
    if end_t:
        hit_h = round((end_t - opened).total_seconds() / 3600, 2)
        if status in ("TP", "SL"):
            ratio = hit_h / est_h if est_h > 0 else 1.0
            verdict = (f"{ratio:.1f}x ✅ within estimate" if ratio <= 1 else
                       f"{ratio:.1f}x ⚠️ late" if ratio <= 2 else
                       f"{ratio:.1f}x 🐢 very late")
    return {
        "status": status,
        "closed_at": end_t.isoformat() if end_t else "",
        "exit_price": px,
        "hit_hours": hit_h,
        "pnl_pct": round(net, 3),
        "pnl_usdt": round(cap * net / 100, 3),
        "runup_pct": round((hi / entry - 1) * 100, 3),
        "drawdown_pct": round((lo / entry - 1) * 100, 3),
        "time_verdict": verdict,
    }
