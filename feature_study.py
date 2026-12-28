import math
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import paper_store as ps
from feed_builder import FRESH_V1_CONFIG, t_critical_95

STUDY_FEATURES = [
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

def _utc_6h_block(ts_str):
    try:
        dt = datetime.fromisoformat(str(ts_str).strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return f"{dt.strftime('%Y-%m-%d')}_B{dt.hour // 6}"
    except Exception:
        return ""

def _prepare_ctrl_shadow_df():
    df = ps.load()
    if df is None or df.empty:
        return pd.DataFrame()
    sub = df[
        (df["source"].astype(str).isin(["CTRL", "shadow"]))
        & (df["status"].astype(str).isin(["TP", "BE", "SL", "EXPIRED"]))
    ].copy()
    if sub.empty:
        return sub

    entry = pd.to_numeric(sub["entry"], errors="coerce")
    sl = pd.to_numeric(sub["sl"], errors="coerce")
    fee = pd.to_numeric(sub["fee_pct"], errors="coerce").fillna(0.0)
    t1_pnl = pd.to_numeric(sub["t1_pnl_pct"], errors="coerce")

    denom = ((entry - sl) / entry) * 100.0 + fee
    valid_d = denom.where(denom > 0.0, np.nan)
    sub["_r1"] = t1_pnl / valid_d
    sub["_block"] = [_utc_6h_block(x) for x in sub["opened_at"]]
    sub["_sort_t"] = sub["opened_at"].astype(str)
    sub = sub.sort_values("_sort_t").reset_index(drop=True)
    return sub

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
    atr = pd.to_numeric(df_in["atr1h_pct"], errors="coerce")
    rsi = pd.to_numeric(df_in["rsi_15m"], errors="coerce")
    ema = pd.to_numeric(df_in["ema20_dist_15m_pct"], errors="coerce")
    slp = pd.to_numeric(df_in["rsi_15m_slope3"], errors="coerce")
    return (
        (atr >= cfg["ATR1H_MIN"])
        & (rsi <= cfg["RSI15_MAX"])
        & (ema <= cfg["EMA20_DIST_15M_MAX"])
        & (slp >= cfg["RSI15_SLOPE3_MIN"])
    )

def build_feature_study_report():
    sub = _prepare_ctrl_shadow_df()
    if len(sub) < 10:
        return f"=== FEATURE STUDY (CTRL+shadow closed={len(sub)}) ===\nInsufficient closed rows (need >= 10)."

    split_idx = int(len(sub) * 0.60)
    train_df = sub.iloc[:split_idx].copy()
    test_df = sub.iloc[split_idx:].copy()

    lines = [
        f"=== FEATURE STUDY (CTRL+shadow closed={len(sub)}: fit60%={len(train_df)}, eval40%={len(test_df)}) ===",
        "12+ comparisons: a single bin can be luck; a feature counts only if the direction holds on the later 40% as well.",
        "Feature | Bin | Fit60%(n,blk,T1win%,avgR,95%CI) | Eval40%(n,blk,T1win%,avgR,95%CI)",
    ]

    for feat in STUDY_FEATURES:
        tr_s = pd.to_numeric(train_df[feat], errors="coerce").dropna()
        if len(tr_s) < 10:
            lines.append(f"{feat}: insufficient non-empty rows ({len(tr_s)})")
            continue
        qs = sorted(set(np.quantile(tr_s, [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]).tolist()))
        if len(qs) < 3:
            lines.append(f"{feat}: low variance (unique quantiles < 3)")
            continue
        tr_vals = pd.to_numeric(train_df[feat], errors="coerce")
        te_vals = pd.to_numeric(test_df[feat], errors="coerce")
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
            lines.append(
                f"{feat} | Q{b_i+1}[{lo:.2f}..{hi:.2f}] | "
                f"60%:{r_tr[0]}/{r_tr[1]}b,{r_tr[2]},{r_tr[3]},{r_tr[4]} | "
                f"40%:{r_te[0]}/{r_te[1]}b,{r_te[2]},{r_te[3]},{r_te[4]}"
            )

    # Fresh_v1 gate pass vs fail on rows with complete feature values
    has_feats = pd.to_numeric(sub["rsi_15m_slope3"], errors="coerce").notnull()
    sub_f = sub[has_feats].copy()
    if not sub_f.empty:
        sp2 = int(len(sub_f) * 0.60)
        tr_f, te_f = sub_f.iloc[:sp2], sub_f.iloc[sp2:]
        g_tr, g_te = _fresh_v1_gate_mask(tr_f), _fresh_v1_gate_mask(te_f)
        p60, f60 = _eval_slice(tr_f[g_tr]), _eval_slice(tr_f[~g_tr])
        p40, f40 = _eval_slice(te_f[g_te]), _eval_slice(te_f[~g_te])
        lines.append("--- FRESH_V1 BASE GATE (PASS vs FAIL on CTRL+shadow) ---")
        lines.append(f"PASS | 60%:{p60[0]}/{p60[1]}b,{p60[2]},{p60[3]},{p60[4]} | 40%:{p40[0]}/{p40[1]}b,{p40[2]},{p40[3]},{p40[4]}")
        lines.append(f"FAIL | 60%:{f60[0]}/{f60[1]}b,{f60[2]},{f60[3]},{f60[4]} | 40%:{f40[0]}/{f40[1]}b,{f40[2]},{f40[3]},{f40[4]}")
    else:
        lines.append("--- FRESH_V1 BASE GATE: no CTRL+shadow closed rows with new feature columns yet ---")

    return "\n".join(lines[:80])

if __name__ == "__main__":
    print(build_feature_study_report())
