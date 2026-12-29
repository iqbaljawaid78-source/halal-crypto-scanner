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
        return "v3b"
    cutoff = datetime(2026, 12, 20, 0, 0, 0, tzinfo=timezone.utc)
    return "v3a" if dt < cutoff else "v3b"

def get_current_rules_hash():
    snap = {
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
    return hashlib.sha256(json.dumps(snap, sort_keys=True).encode("utf-8")).hexdigest()[:12]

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

def _prepare_ctrl_shadow_df():
    df = ps.load()
    if df is None or df.empty:
        return pd.DataFrame(), "v3b", ""
    cur_hash = get_current_rules_hash()
    df["_epoch"] = [derive_rules_epoch(x) for x in df["opened_at"]]
    sub = df[
        (df["source"].astype(str).isin(["CTRL", "shadow"]))
        & (df["status"].astype(str).isin(["TP", "BE", "SL", "EXPIRED"]))
        & (df["_epoch"] == "v3b")
    ].copy()
    if "rules_hash" in sub.columns:
        non_empty_h = sub[sub["rules_hash"].astype(str).str.strip() != ""]
        if len(non_empty_h) >= 30:
            sub = non_empty_h[non_empty_h["rules_hash"].astype(str).str.strip() == cur_hash].copy()
    if sub.empty:
        return sub, "v3b", cur_hash

    entry = pd.to_numeric(sub["entry"], errors="coerce")
    sl = pd.to_numeric(sub["sl"], errors="coerce")
    fee = pd.to_numeric(sub["fee_pct"], errors="coerce").fillna(0.0)
    t1_pnl = pd.to_numeric(sub["t1_pnl_pct"], errors="coerce")

    denom = ((entry - sl) / entry) * 100.0 + fee
    valid_d = denom.where(denom > 0.0, np.nan)
    sub["_r1"] = t1_pnl / valid_d
    sub["_block"] = [_utc_6h_block(x) for x in sub["opened_at"]]
    sub = sub.sort_values("opened_at").reset_index(drop=True)
    return sub, "v3b", cur_hash
def _eval_slice(sl_df):
    n_rows = int(len(sl_df))
    if n_rows == 0:
        return 0, 0, "n/a", "n/a", "n/a"
    t1_st = sl_df["t1_status"].astype(str)
    tp_c = int((t1_st == "TP").sum())
    sl_c = int((t1_st == "SL").sum())
    res_d = tp_c + sl_c
    win_pct = f"{(tp_c / res_d * 100.0):.1f}%" if res_d > 0 else "n/a"

    valid = sl_df[(sl_df["_block"] != "") & (sl_df["_r1"].notnull())]
    if valid.empty:
        return n_rows, 0, win_pct, "n/a", "n/a"
    blk_means = [float(g["_r1"].mean()) for _, g in valid.groupby("_block")]
    n_blk = len(blk_means)
    avg_r = float(np.mean(blk_means))
    if n_blk >= 2:
        sd = float(np.std(blk_means, ddof=1))
        m = t_critical_95(n_blk - 1) * (sd / math.sqrt(n_blk))
        ci_s = f"[{avg_r - m:+.2f},{avg_r + m:+.2f}]"
    else:
        ci_s = "insuff"
    return n_rows, n_blk, win_pct, f"{avg_r:+.2f}R", ci_s

def _fresh_v1_gate_mask(df_in):
    cfg = FRESH_V1_CONFIG
    atr = _num_series(df_in, "atr1h_pct")
    rsi = _num_series(df_in, "rsi_15m")
    ema = _num_series(df_in, "ema20_dist_15m_pct")
    slp = _num_series(df_in, "rsi_15m_slope3")
    return (
        (atr >= cfg["ATR1H_MIN"])
        & (rsi <= cfg["RSI15_MAX"])
        & (ema <= cfg["EMA20_DIST_15M_MAX"])
        & (slp >= cfg["RSI15_SLOPE3_MIN"])
    )

def build_feature_study_report():
    sub, epoch_lbl, cur_hash = _prepare_ctrl_shadow_df()
    if len(sub) < 10:
        return f"=== FEATURE STUDY (epoch={epoch_lbl}, hash={cur_hash}, closed={len(sub)}) ===\nInsufficient closed rows (need >= 10)."

    split_idx = int(len(sub) * 0.60)
    train_df = sub.iloc[:split_idx].copy()
    test_df = sub.iloc[split_idx:].copy()

    lines = [
        f"=== FEATURE STUDY (epoch={epoch_lbl}, hash={cur_hash}, CTRL+shadow closed={len(sub)}: fit60%={len(train_df)}, eval40%={len(test_df)}) ===",
        "55 comparisons (11 features x 5 bins): a single bin can be luck; a feature counts only if the direction holds on the later 40% as well.",
        "Feature | Spearman(fit60%,eval40%,dir) | Q1..Q5 Summary (Fit60% -> Eval40%)",
    ]

    same_dir_cnt = 0
    tested_feats = 0
    for feat in STUDY_FEATURES:
        tr_vals = _num_series(train_df, feat)
        te_vals = _num_series(test_df, feat)
        sp_tr = _spearman_corr(tr_vals, train_df["_r1"])
        sp_te = _spearman_corr(te_vals, test_df["_r1"])
        dir_ok = False
        if sp_tr is not None and sp_te is not None:
            tested_feats += 1
            if (sp_tr > 0 and sp_te > 0) or (sp_tr < 0 and sp_te < 0):
                same_dir_cnt += 1
                dir_ok = True
        sp_str = f"rho={sp_tr:+.3f}/{sp_te:+.3f}({'SAME' if dir_ok else 'FLIP'})" if (sp_tr is not None and sp_te is not None) else "rho=n/a"

        tr_clean = tr_vals.dropna()
        if len(tr_clean) < 10:
            lines.append(f"{feat} | {sp_str} | insufficient rows ({len(tr_clean)})")
            continue
        qs = sorted(set(np.quantile(tr_clean, [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]).tolist()))
        if len(qs) < 3:
            lines.append(f"{feat} | {sp_str} | low variance (unique quantiles < 3)")
            continue
        bin_parts = []
        for b_i in range(len(qs) - 1):
            lo, hi = qs[b_i], qs[b_i + 1]
            if b_i == 0:
                m_tr = tr_vals.notnull() & (tr_vals <= hi)
                m_te = te_vals.notnull() & (te_vals <= hi)
            elif b_i == len(qs) - 2:
                m_tr = tr_vals.notnull() & (tr_vals > lo)
                m_te = te_vals.notnull() & (te_vals > lo)
            else:
                m_tr = tr_vals.notnull() & (tr_vals > lo) & (tr_vals <= hi)
                m_te = te_vals.notnull() & (te_vals > lo) & (te_vals <= hi)
            r_tr = _eval_slice(train_df[m_tr])
            r_te = _eval_slice(test_df[m_te])
            bin_parts.append(f"Q{b_i+1}[{lo:.1f}..{hi:.1f}]:{r_tr[3]}{r_tr[4]}->{r_te[3]}{r_te[4]}")
        lines.append(f"{feat} | {sp_str} | " + " ; ".join(bin_parts))

    lines.append(f"Direction consistency across 60%->40% split: {same_dir_cnt}/{tested_feats} features kept same Spearman sign.")

    has_feats = _num_series(sub, "rsi_15m_slope3").notnull()
    sub_f = sub[has_feats].copy()
    if not sub_f.empty:
        sp2 = int(len(sub_f) * 0.60)
        tr_f, te_f = sub_f.iloc[:sp2], sub_f.iloc[sp2:]
        g_tr, g_te = _fresh_v1_gate_mask(tr_f), _fresh_v1_gate_mask(te_f)
        p60, f60 = _eval_slice(tr_f[g_tr]), _eval_slice(tr_f[~g_tr])
        p40, f40 = _eval_slice(te_f[g_te]), _eval_slice(te_f[~g_te])
        lines.append("--- FRESH_V1 BASE GATE (PASS vs FAIL on CTRL+shadow, epoch=v3b) ---")
        lines.append(f"PASS | 60%:{p60[0]}/{p60[1]}b,{p60[2]},{p60[3]},{p60[4]} | 40%:{p40[0]}/{p40[1]}b,{p40[2]},{p40[3]},{p40[4]}")
        lines.append(f"FAIL | 60%:{f60[0]}/{f60[1]}b,{f60[2]},{f60[3]},{f60[4]} | 40%:{f40[0]}/{f40[1]}b,{f40[2]},{f40[3]},{f40[4]}")

    return "\n".join(lines[:80])

if __name__ == "__main__":
    print(build_feature_study_report())
