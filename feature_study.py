import json
import math
import hashlib
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import paper_store as ps
import engine
from feed_builder import FRESH_V1_CONFIG, FEED_RANK_CONFIG, t_critical_95

STUDY_FEATURES = [
    "score_pts",
    "score_n",
    "atr1h_pct",
    "rsi_15m",
    "rsi_15m_slope3",
    "ema20_dist_15m_pct",
    "chg_24h_pct",
    "hi24_dist_pct",
    "adx_1h",
    "vol_ratio_1h",
    "candles_since_rsi65_cross",
]

def _parse_iso_dt(ts_str):
    try:
        dt = datetime.fromisoformat(str(ts_str).strip())
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except Exception:
        return None

def derive_rules_epoch(opened_at_str):
    dt = _parse_iso_dt(opened_at_str)
    if dt is None:
        return "v3c"
    c_20 = datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc)
    c_22 = datetime(2026, 12, 22, 0, 0, 0, tzinfo=timezone.utc)
    if dt < c_20:
        return "v3a"
    if dt < c_22:
        return "v3b"
    return "v3c"

def get_current_rules_hash():
    snap = {
        "MODEL_VERSION": getattr(engine, "MODEL_VERSION", "unknown"),
        "BTC_TIER_PROFILE": getattr(engine, "BTC_TIER_PROFILE", "live"),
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
    return hashlib.sha256(json.dumps(snap, sort_keys=True).encode("utf-8")).hexdigest()[:12]

def _utc_1h_block(ts_str):
    dt = _parse_iso_dt(ts_str)
    if dt is None:
        return ""
    return dt.strftime("%Y-%m-%d_%H")

def _utc_6h_block(ts_str):
    dt = _parse_iso_dt(ts_str)
    if dt is None:
        return ""
    return f"{dt.strftime('%Y-%m-%d')}_B{dt.hour // 6}"

def _num_series(df_in, col_name):
    s = df_in[col_name].astype(str)
    if col_name == "score_pts":
        s = s.str.replace("pts", "", regex=False).str.strip()
    return pd.to_numeric(s, errors="coerce")

def _spearman_corr(x_s, y_s):
    valid = pd.DataFrame({"x": x_s, "y": y_s}).dropna()
    if len(valid) < 5:
        return None
    rx = valid["x"].rank()
    ry = valid["y"].rank()
    if rx.std() == 0 or ry.std() == 0:
        return None
    return float(rx.corr(ry))

def _attach_r(df_in):
    out = df_in.copy()
    entry = pd.to_numeric(out["entry"], errors="coerce")
    sl = pd.to_numeric(out["sl"], errors="coerce")
    fee = pd.to_numeric(out["fee_pct"], errors="coerce").fillna(0.0)
    t1_pnl = pd.to_numeric(out["t1_pnl_pct"], errors="coerce")
    denom = ((entry - sl) / entry) * 100.0 + fee
    valid_d = denom.where(denom > 0.0, np.nan)
    out["_r1"] = t1_pnl / valid_d
    out["_b6"] = [_utc_6h_block(x) for x in out["opened_at"]]
    out["_b1"] = [_utc_1h_block(x) for x in out["opened_at"]]
    return out
def _eval_slice(sl_df):
    n_rows = int(len(sl_df))
    if n_rows == 0:
        return 0, 0, "n/a", "n/a", "n/a"
    t1_st = sl_df["t1_status"].astype(str)
    tp_c = int((t1_st == "TP").sum())
    sl_c = int((t1_st == "SL").sum())
    res_d = tp_c + sl_c
    win_pct = f"{(tp_c / res_d * 100.0):.1f}%" if res_d > 0 else "n/a"
    valid = sl_df[(sl_df["_b6"] != "") & (sl_df["_r1"].notnull())]
    if valid.empty:
        return n_rows, 0, win_pct, "n/a", "n/a"
    blk_means = [float(g["_r1"].mean()) for _, g in valid.groupby("_b6")]
    n_blk = len(blk_means)
    avg_r = float(np.mean(blk_means))
    if n_blk >= 2:
        sd = float(np.std(blk_means, ddof=1))
        m = t_critical_95(n_blk - 1) * (sd / math.sqrt(n_blk))
        ci_s = f"[{avg_r - m:+.2f},{avg_r + m:+.2f}]"
    else:
        ci_s = "insuff"
    return n_rows, n_blk, win_pct, f"{avg_r:+.2f}R", ci_s

def _chosen_vs_random_lines(closed_v3c):
    ctrl = closed_v3c[(closed_v3c["source"] == "CTRL") & (closed_v3c["_b1"] != "") & (closed_v3c["_r1"].notnull())]
    ctrl_by_h = {h: float(g["_r1"].mean()) for h, g in ctrl.groupby("_b1")}
    out = [f"--- ARMS vs CTRL (same 1h block excess R only, epoch=v3c, CTRL hrs={len(ctrl_by_h)}, closed={len(ctrl)}) ---"]
    room_reg_dt = datetime(2026, 12, 29, 0, 0, 0, tzinfo=timezone.utc)
    for arm_src, arm_lbl in [("feed", "feed(fresh)"), ("feed_order", "feed_order"), ("feed_old", "feed_old"), ("feed_room", "feed_room(2026-12-29+)")]:
        arm = closed_v3c[(closed_v3c["source"] == arm_src) & (closed_v3c["_b1"] != "") & (closed_v3c["_r1"].notnull())].copy()
        if arm_src == "feed_room" and not arm.empty:
            arm = arm[[(_parse_iso_dt(x) or room_reg_dt) >= room_reg_dt for x in arm["opened_at"]]].copy()
        closed_cnt = int(len(arm))
        hrs_cov = int(arm["_b1"].nunique()) if not arm.empty else 0
        diffs = []
        for h, g in arm.groupby("_b1"):
            if h in ctrl_by_h:
                diffs.append(float(g["_r1"].mean()) - ctrl_by_h[h])
        n_m = len(diffs)
        if n_m >= 2:
            m_ex = float(np.mean(diffs))
            sd = float(np.std(diffs, ddof=1))
            ci = t_critical_95(n_m - 1) * (sd / math.sqrt(n_m))
            out.append(f"{arm_lbl}: closed={closed_cnt}, hrs={hrs_cov}, matched_1h={n_m}, excess_vs_CTRL={m_ex:+.2f}R [{m_ex-ci:+.2f},{m_ex+ci:+.2f}]")
        elif n_m == 1:
            out.append(f"{arm_lbl}: closed={closed_cnt}, hrs={hrs_cov}, matched_1h=1, excess_vs_CTRL={diffs[0]:+.2f}R [insuff]")
        else:
            out.append(f"{arm_lbl}: closed={closed_cnt}, hrs={hrs_cov}, matched_1h=0 (no closed rows yet)")
    return out

def build_feature_study_report():
    df = ps.load()
    if df is None or df.empty:
        return "=== FEATURE STUDY ===\nNo rows available."
    cur_hash = get_current_rules_hash()
    df["_epoch"] = [derive_rules_epoch(x) for x in df["opened_at"]]
    closed_all = _attach_r(df[(df["status"].isin(["TP", "BE", "SL", "EXPIRED"])) & (df["_epoch"] == "v3c")].copy())
    sub = closed_all[closed_all["source"].isin(["CTRL", "shadow"])].sort_values("opened_at").reset_index(drop=True)
    if len(sub) < 10:
        return f"=== FEATURE STUDY (epoch=v3c, hash={cur_hash}, closed={len(sub)}) ===\nInsufficient rows."

    sp = int(len(sub) * 0.60)
    tr_all, te_all = sub.iloc[:sp].copy(), sub.iloc[sp:].copy()
    bull_df = sub[sub["btc_tier"].astype(str).str.upper() == "BULLISH"].copy()
    bear_df = sub[sub["btc_tier"].astype(str).str.upper().isin(["TIER1_MILD", "TIER2_SEVERE"])].copy()

    lines = [
        f"=== FEATURE STUDY (epoch=v3c, hash={cur_hash}, CTRL+shadow closed={len(sub)}: fit60%={len(tr_all)}, eval40%={len(te_all)}) ===",
        "55 comparisons (11 features x 5 bins): only features agreeing across fit60%, eval40%, BULLISH, and TIER1/TIER2 are listed.",
    ]

    agreed_feats = []
    for feat in STUDY_FEATURES:
        r_tr = _spearman_corr(_num_series(tr_all, feat), tr_all["_r1"])
        r_te = _spearman_corr(_num_series(te_all, feat), te_all["_r1"])
        r_bu = _spearman_corr(_num_series(bull_df, feat), bull_df["_r1"])
        r_be = _spearman_corr(_num_series(bear_df, feat), bear_df["_r1"])
        vals = [r_tr, r_te, r_bu, r_be]
        if all(v is not None for v in vals) and (all(v > 0 for v in vals) or all(v < 0 for v in vals)):
            agreed_feats.append(feat)
            lines.append(f"AGREED {feat}: fit={r_tr:+.3f}, eval={r_te:+.3f}, BULL(n={len(bull_df)})={r_bu:+.3f}, T1/T2(n={len(bear_df)})={r_be:+.3f}")
    if not agreed_feats:
        lines.append("AGREED features across all 4 slices (fit60%, eval40%, BULLISH, TIER1/TIER2): 0/11")

    h_vals = _num_series(sub, "hi24_dist_pct")
    r_vals = _num_series(sub, "rsi_15m")
    valid_2x2 = sub[h_vals.notnull() & r_vals.notnull()].copy()
    if len(valid_2x2) >= 10:
        h_med = float(h_vals.dropna().median())
        r_med = float(r_vals.dropna().median())
        lines.append(f"--- 2x2 MEDIAN SPLIT: hi24_dist_pct (med={h_med:.2f}) x rsi_15m (med={r_med:.1f}) ---")
        hv = _num_series(valid_2x2, "hi24_dist_pct")
        rv = _num_series(valid_2x2, "rsi_15m")
        for lbl, m in [
            ("FarHi & LowRSI", (hv >= h_med) & (rv < r_med)),
            ("FarHi & HighRSI", (hv >= h_med) & (rv >= r_med)),
            ("NearHi & LowRSI", (hv < h_med) & (rv < r_med)),
            ("NearHi & HighRSI", (hv < h_med) & (rv >= r_med)),
        ]:
            ev = _eval_slice(valid_2x2[m])
            lines.append(f"  {lbl}: n={ev[0]}/{ev[1]}b, T1win={ev[2]}, avgR={ev[3]} {ev[4]}")

    lines.extend(_chosen_vs_random_lines(closed_all))
    return "\n".join(lines[:80])

if __name__ == "__main__":
    print(build_feature_study_report())
