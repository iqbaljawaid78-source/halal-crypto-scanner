import json
import math
import os
import random
from datetime import datetime, timezone

LEDGER_FILE = "append_only_ledger.jsonl"
FEE_SLIPPAGE_DRAG = 0.0030  # 0.20% exchange fees + 0.10% slippage
EXPIRY_HOURS = 24

def _wilson_ci(hits: int, n: int) -> tuple:
    if n <= 0:
        return 0.0, 0.0
    z = 1.96
    p = hits / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return round(max(0.0, (center - half) * 100.0), 1), round(min(100.0, (center + half) * 100.0), 1)

def append_setup_record(setup: dict, cohort: str = "ACTIVE"):
    """
    Append-only immutable record. cohort in ('ACTIVE', 'CTRL', 'SHADOW').
    Never edits or deletes prior entries.
    """
    existing_ids = set()
    if os.path.exists(LEDGER_FILE):
        with open(LEDGER_FILE, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    existing_ids.add(json.loads(line).get("setup_id"))

    ts_utc = datetime.now(timezone.utc).isoformat()
    hour_bucket = ts_utc[:13]
    setup_id = f"{cohort}:{setup['symbol']}:{setup.get('exchange','Binance')}:{hour_bucket}"
    if setup_id in existing_ids:
        return

    record = {
        "event": "PUBLISHED",
        "setup_id": setup_id,
        "cohort": cohort,
        "symbol": setup["symbol"],
        "exchange": setup.get("exchange", "Binance"),
        "entry": float(setup["entry"]),
        "sl": float(setup["sl"]),
        "tp1": float(setup["tp1"]),
        "tp2": float(setup.get("tp2", setup["tp1"])),
        "model_version": setup.get("model_version", "v2.4-hardened"),
        "published_at": ts_utc,
    }
    with open(LEDGER_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

def log_batch_with_baselines(active_setups: list, shadow_setups: list, universe_pool: list):
    """Logs ACTIVE setups, matched CTRL random coins with identical exit rules, and SHADOW rejected setups."""
    for s in active_setups:
        append_setup_record(s, cohort="ACTIVE")
        # Pick a matched CTRL random coin not in active setups
        active_syms = {x["symbol"] for x in active_setups}
        ctrl_candidates = [c for c in universe_pool if c["symbol"] not in active_syms and c.get("entry", 0) > 0]
        if ctrl_candidates:
            rnd = random.choice(ctrl_candidates)
            entry_p = float(rnd["entry"])
            sl_pct = (float(s["entry"]) - float(s["sl"])) / float(s["entry"])
            tp1_pct = (float(s["tp1"]) - float(s["entry"])) / float(s["entry"])
            ctrl_rec = {
                "symbol": rnd["symbol"],
                "exchange": rnd.get("exchange", "Binance"),
                "entry": entry_p,
                "sl": round(entry_p * (1.0 - sl_pct), 8),
                "tp1": round(entry_p * (1.0 + tp1_pct), 8),
                "tp2": round(entry_p * (1.0 + tp1_pct * 1.3), 8),
                "model_version": s.get("model_version", "v2.4-hardened"),
            }
            append_setup_record(ctrl_rec, cohort="CTRL")

    for sh in shadow_setups[:10]:
        if sh.get("entry", 0) > 0 and sh.get("sl", 0) > 0 and sh.get("tp1", 0) > 0:
            append_setup_record(sh, cohort="SHADOW")

def resolve_from_candles(setup_rec: dict, candles_15m: list, data_available: bool = True) -> dict:
    """
    Resolves outcome strictly from candle High/Low after published_at.
    Rule: If same candle touches both SL and TP -> resolves as SL.
    Applies 0.30% combined fees + slippage, 24h expiry, and NO_DATA states.
    """
    if not data_available or not candles_15m:
        return {"status": "NO_DATA", "r_multiple": 0.0}

    entry = setup_rec["entry"]
    sl = setup_rec["sl"]
    tp1 = setup_rec["tp1"]
    risk = max(entry - sl, entry * 0.005)
    pub_dt = datetime.fromisoformat(setup_rec["published_at"])

    for c in candles_15m:
        c_ts = datetime.fromtimestamp(c["time"], tz=timezone.utc)
        if c_ts <= pub_dt:
            continue
        hi, lo = float(c["high"]), float(c["low"])
        # Same candle touches both SL and TP -> pessimistic SL resolution
        if lo <= sl:
            net_pnl = ((sl - entry) / entry) - FEE_SLIPPAGE_DRAG
            r_mult = round((net_pnl * entry) / risk, 2)
            return {"status": "SL_HIT", "r_multiple": r_mult, "resolved_at": c_ts.isoformat()}
        if hi >= tp1:
            net_pnl = ((tp1 - entry) / entry) - FEE_SLIPPAGE_DRAG
            r_mult = round((net_pnl * entry) / risk, 2)
            return {"status": "TP1_HIT", "r_multiple": r_mult, "resolved_at": c_ts.isoformat()}

    age_h = (datetime.now(timezone.utc) - pub_dt).total_seconds() / 3600.0
    if age_h >= EXPIRY_HOURS:
        return {"status": "EXPIRED", "r_multiple": round(-FEE_SLIPPAGE_DRAG * entry / risk, 2)}
    return {"status": "OPEN", "r_multiple": 0.0}

def compute_all_time_summary() -> dict:
    """Computes all-time N, win rate, 95% Wilson CI, mean R-multiple, and Excess over CTRL."""
    if not os.path.exists(LEDGER_FILE):
        return {}
    published, resolutions = {}, {}
    with open(LEDGER_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("event") == "PUBLISHED":
                published[row["setup_id"]] = row
            elif row.get("event") == "RESOLVED":
                resolutions[row["setup_id"]] = row

    stats = {}
    for cohort in ("ACTIVE", "CTRL", "SHADOW"):
        items = [resolutions[sid] for sid, p in published.items() if p["cohort"] == cohort and sid in resolutions and resolutions[sid]["status"] in ("TP1_HIT", "SL_HIT", "EXPIRED")]
        n = len(items)
        wins = sum(1 for x in items if x["status"] == "TP1_HIT")
        wr = round((wins / n) * 100.0, 1) if n > 0 else 0.0
        ci_lo, ci_hi = _wilson_ci(wins, n)
        mean_r = round(sum(x.get("r_multiple", 0.0) for x in items) / n, 3) if n > 0 else 0.0
        stats[cohort] = {"n": n, "wins": wins, "win_rate": wr, "ci_low": ci_lo, "ci_high": ci_hi, "mean_r": mean_r}

    stats["excess_over_ctrl_r"] = round(stats["ACTIVE"]["mean_r"] - stats["CTRL"]["mean_r"], 3)
    stats["excess_over_ctrl_wr"] = round(stats["ACTIVE"]["win_rate"] - stats["CTRL"]["win_rate"], 1)
    return stats
