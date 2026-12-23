MIN_SL_PCT = 0.80
MAX_SL_PCT = 1.50

def fmt_price(p) -> str:
    try:
        if p is None or str(p).strip() in ("", "None", "nan", "NaN"):
            return "—"
        val = float(p)
        if val <= 0:
            return "—"
    except Exception:
        return "—"
    if val >= 1:
        return f"${val:,.4f}"
    if val >= 0.01:
        return f"${val:.5f}"
    if val >= 0.0001:
        return f"${val:.6f}"
    return f"${val:.8f}"

def safe_sl(entry: float, raw_sl: float) -> tuple:
    sl_pct = (entry - raw_sl) / entry * 100
    sl_pct = max(MIN_SL_PCT, min(MAX_SL_PCT, sl_pct))
    sl_price = entry * (1 - sl_pct / 100)
    return sl_price, sl_pct

def rr_ok(entry: float, sl: float, t1: float, fee_pct: float = 0.0) -> bool:
    net_risk = ((entry - sl) / entry * 100) + fee_pct
    net_reward = ((t1 - entry) / entry * 100) - fee_pct
    return net_risk > 0 and net_reward >= net_risk

def calc_position_size(
    account_balance,
    risk_pct,
    sl_pct,
    fee_pct,
    entry_price,
    btc_tier="BULLISH",
    open_positions_count=0,
    open_risk_pct=0.0,
    max_total_risk_pct=3.0,
    max_positions=3,
    min_notional=10.0,
):
    tier_u = str(btc_tier or "").strip().upper()
    if tier_u == "TIER3_CRASH":
        return {"usdt": 0.0, "qty": 0.0, "max_loss": 0.0, "too_small": False, "note": "Tier 3 Crash Lock (0x)"}

    if int(open_positions_count) >= int(max_positions):
        return {"usdt": 0.0, "qty": 0.0, "max_loss": 0.0, "too_small": False, "note": f"Max {max_positions} open positions reached"}

    rem_risk_pct = max(0.0, float(max_total_risk_pct) - float(open_risk_pct))
    if rem_risk_pct <= 0.0:
        return {"usdt": 0.0, "qty": 0.0, "max_loss": 0.0, "too_small": False, "note": f"Total open risk cap ({max_total_risk_pct:.1f}%) reached"}

    eff_risk_pct = min(float(risk_pct), rem_risk_pct)
    risk_budget = float(account_balance) * (eff_risk_pct / 100.0)
    eff_stop_pct = float(sl_pct) + float(fee_pct) + 0.10
    if eff_stop_pct <= 0.0 or float(entry_price) <= 0.0:
        return {"usdt": 0.0, "qty": 0.0, "max_loss": 0.0, "too_small": False, "note": "Invalid stop/entry"}

    raw_usdt = risk_budget / (eff_stop_pct / 100.0)
    raw_usdt = min(raw_usdt, float(account_balance))

    tier_mult = 0.5 if tier_u == "TIER2_SEVERE" else 1.0
    sized_usdt = raw_usdt * tier_mult

    # Lot rounding (never round up above sized_usdt)
    ep = float(entry_price)
    raw_qty = sized_usdt / ep
    if ep >= 1000:
        qty = round(raw_qty, 5)
    elif ep >= 10:
        qty = round(raw_qty, 3)
    elif ep >= 0.1:
        qty = round(raw_qty, 1)
    else:
        qty = round(raw_qty, 0)

    final_usdt = round(qty * ep, 2)
    if final_usdt < float(min_notional):
        return {
            "usdt": 0.0,
            "qty": 0.0,
            "max_loss": 0.0,
            "too_small": True,
            "note": f"too small (calc ${final_usdt:.2f} < ~${min_notional:.0f} approx. min notional — not an exchange rule)",
        }

    actual_max_loss = round(final_usdt * (eff_stop_pct / 100.0), 2)
    note_parts = [f"Stop+Fee+0.1%={eff_stop_pct:.2f}%"]
    if tier_mult < 1.0:
        note_parts.append("Tier 2 x0.5")
    if eff_risk_pct < float(risk_pct):
        note_parts.append(f"Capped to {eff_risk_pct:.2f}% rem risk")
    return {
        "usdt": final_usdt,
        "qty": qty,
        "max_loss": actual_max_loss,
        "too_small": False,
        "note": " · ".join(note_parts),
    }
