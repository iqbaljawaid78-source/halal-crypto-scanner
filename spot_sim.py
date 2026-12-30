import os
import time
import requests
from datetime import datetime, timezone
import pandas as pd
import paper_store as ps
from user_auth import load_users, _save_all_users

SIM_FILE = "sim_orders.csv"
SIM_COLS = [
    "order_id",
    "username",
    "exchange",
    "symbol",
    "side",
    "order_type",
    "limit_price",
    "exec_price",
    "qty",
    "usdt_amount",
    "fee_usdt",
    "status",
    "created_at",
    "filled_at",
    "note",
]

FEE_RATE = 0.001

def get_live_spot_price(symbol, exchange="Binance"):
    sym = str(symbol or "").strip().upper()
    ex = str(exchange or "Binance").strip()
    urls = []
    if ex == "KuCoin":
        urls = [
            ("kucoin", "https://api.kucoin" + f".com/api/v1/market/orderbook/level1?symbol={sym}-USDT"),
            ("binance", "https://api.binance" + f".com/api/v3/ticker/price?symbol={sym}USDT"),
            ("binance_us", "https://api.binance" + f".us/api/v3/ticker/price?symbol={sym}USDT"),
        ]
    elif ex == "MEXC":
        urls = [
            ("mexc", "https://api.mexc" + f".com/api/v3/ticker/price?symbol={sym}USDT"),
            ("binance", "https://api.binance" + f".com/api/v3/ticker/price?symbol={sym}USDT"),
            ("kucoin", "https://api.kucoin" + f".com/api/v1/market/orderbook/level1?symbol={sym}-USDT"),
        ]
    else:
        urls = [
            ("binance", "https://api.binance" + f".com/api/v3/ticker/price?symbol={sym}USDT"),
            ("binance_us", "https://api.binance" + f".us/api/v3/ticker/price?symbol={sym}USDT"),
            ("kucoin", "https://api.kucoin" + f".com/api/v1/market/orderbook/level1?symbol={sym}-USDT"),
            ("mexc", "https://api.mexc" + f".com/api/v3/ticker/price?symbol={sym}USDT"),
        ]

    for src, u in urls:
        try:
            r = requests.get(u, timeout=4)
            if r.status_code != 200:
                continue
            js = r.json()
            if src == "kucoin":
                p = float((js.get("data") or {}).get("price") or 0.0)
            else:
                p = float(js.get("price") or 0.0)
            if p > 0:
                return p
        except Exception:
            continue
    return 0.0

def get_spot_chart_df(symbol, exchange="Binance", interval="1h", limit=72):
    sym = str(symbol or "").strip().upper()
    ex = str(exchange or "Binance").strip()
    klines_urls = []
    if ex == "MEXC":
        klines_urls = [
            "https://api.mexc" + f".com/api/v3/klines?symbol={sym}USDT&interval={interval}&limit={limit}",
            "https://api.binance" + f".com/api/v3/klines?symbol={sym}USDT&interval={interval}&limit={limit}",
            "https://api.binance" + f".us/api/v3/klines?symbol={sym}USDT&interval={interval}&limit={limit}",
        ]
    else:
        klines_urls = [
            "https://api.binance" + f".com/api/v3/klines?symbol={sym}USDT&interval={interval}&limit={limit}",
            "https://api.binance" + f".us/api/v3/klines?symbol={sym}USDT&interval={interval}&limit={limit}",
            "https://api.mexc" + f".com/api/v3/klines?symbol={sym}USDT&interval={interval}&limit={limit}",
        ]

    for u in klines_urls:
        try:
            r = requests.get(u, timeout=5)
            if r.status_code != 200:
                continue
            raw = r.json()
            if not isinstance(raw, list) or len(raw) < 5:
                continue
            rows = []
            for k in raw:
                ts = datetime.fromtimestamp(int(k[0]) / 1000.0, tz=timezone.utc)
                rows.append({
                    "Time": ts.strftime("%m-%d %H:%M"),
                    "Open": float(k[1]),
                    "High": float(k[2]),
                    "Low": float(k[3]),
                    "Close": float(k[4]),
                    "Volume": float(k[5]),
                })
            return pd.DataFrame(rows)
        except Exception:
            continue
    return pd.DataFrame()

def load_sim_orders():
    is_gs, _ = ps.get_storage_status()
    if is_gs:
        try:
            ws = ps._open_named_worksheet("sim_orders", SIM_COLS, default_rows=500)
            headers, rows = ps._ensure_headers(ws, SIM_COLS)
            if not rows:
                return pd.DataFrame(columns=SIM_COLS)
            hlen = len(headers)
            padded = [(r + [""] * (hlen - len(r)))[:hlen] for r in rows]
            raw = pd.DataFrame(padded, columns=headers)
            for c in SIM_COLS:
                if c not in raw.columns:
                    raw[c] = ""
            return raw[SIM_COLS].copy()
        except Exception:
            return pd.DataFrame(columns=SIM_COLS)
    if os.path.exists(SIM_FILE):
        try:
            raw = pd.read_csv(SIM_FILE, dtype=str, keep_default_na=False)
            for c in SIM_COLS:
                if c not in raw.columns:
                    raw[c] = ""
            return raw[SIM_COLS].copy()
        except Exception:
            pass
    return pd.DataFrame(columns=SIM_COLS)
def _save_sim_orders(df_ord):
    out = df_ord.copy()
    for c in SIM_COLS:
        if c not in out.columns:
            out[c] = ""
    out = out[SIM_COLS].fillna("")
    is_gs, _ = ps.get_storage_status()
    if is_gs:
        ws = ps._open_named_worksheet("sim_orders", SIM_COLS, default_rows=max(500, len(out) + 50))
        matrix = [SIM_COLS] + [[str(r[c]) for c in SIM_COLS] for _, r in out.iterrows()]
        ps._gsheet_retry(lambda: ws.clear())
        end_let = ps._col_letter(len(SIM_COLS))
        ps._gsheet_retry(lambda: ws.update(range_name=f"A1:{end_let}{len(matrix)}", values=matrix, value_input_option="RAW"))
    else:
        out.to_csv(SIM_FILE, index=False)

def _set_user_wallet(username, new_bal):
    u_clean = str(username or "").strip().lower()
    df_u = load_users()
    if df_u.empty:
        return
    mask = df_u["username"].astype(str).str.strip().str.lower() == u_clean
    if mask.any():
        idx = df_u[mask].index[0]
        df_u.at[idx, "wallet_usdt"] = f"{max(0.0, float(new_bal)):.4f}"
        _save_all_users(df_u)

def get_user_portfolio(username):
    u_clean = str(username or "").strip().lower()
    df_u = load_users()
    usdt_avail = 300.0
    if not df_u.empty:
        m = df_u["username"].astype(str).str.strip().str.lower() == u_clean
        if m.any():
            try:
                usdt_avail = float(df_u[m].iloc[0]["wallet_usdt"])
            except Exception:
                usdt_avail = 300.0

    df_o = load_sim_orders()
    user_orders = df_o[df_o["username"].astype(str).str.strip().str.lower() == u_clean].copy() if not df_o.empty else pd.DataFrame(columns=SIM_COLS)
    holdings = {}
    locked_usdt = 0.0
    locked_qty = {}

    for _, r in user_orders.iterrows():
        st = str(r["status"]).strip().upper()
        side = str(r["side"]).strip().upper()
        sym = str(r["symbol"]).strip().upper()
        ex = str(r["exchange"]).strip()
        key = (ex, sym)
        qty = float(r["qty"] or 0.0)
        amt = float(r["usdt_amount"] or 0.0)

        if st == "FILLED":
            if side == "BUY":
                prev = holdings.get(key, {"qty": 0.0, "cost": 0.0})
                prev["qty"] += qty
                prev["cost"] += amt
                holdings[key] = prev
            elif side == "SELL":
                prev = holdings.get(key, {"qty": 0.0, "cost": 0.0})
                if prev["qty"] > 0:
                    avg_c = prev["cost"] / prev["qty"]
                    prev["qty"] = max(0.0, prev["qty"] - qty)
                    prev["cost"] = max(0.0, prev["qty"] * avg_c)
                    holdings[key] = prev
        elif st == "OPEN":
            if side == "BUY":
                locked_usdt += amt
            elif side == "SELL":
                locked_qty[key] = locked_qty.get(key, 0.0) + qty

    clean_holdings = {}
    for k, v in holdings.items():
        if v["qty"] > 1e-8:
            lk = locked_qty.get(k, 0.0)
            clean_holdings[k] = {
                "qty": v["qty"],
                "avail_qty": max(0.0, v["qty"] - lk),
                "avg_buy": v["cost"] / v["qty"] if v["qty"] > 0 else 0.0,
                "cost_usdt": v["cost"],
            }
    return usdt_avail, locked_usdt, clean_holdings, user_orders
def place_buy_order(username, exchange, symbol, order_type, usdt_spend, limit_price=0.0, max_allowed_trades=99999):
    u_clean = str(username or "").strip().lower()
    usdt_avail, _, _, u_orders = get_user_portfolio(u_clean)
    if len(u_orders) >= int(max_allowed_trades):
        return False, f"آپ کے پلان کی زیادہ سے زیادہ {max_allowed_trades} مشق آرڈرز کی حد پوری ہو چکی ہے۔"
    if usdt_spend < 5.0:
        return False, "کم از کم $5.00 کا آرڈر لگائیں۔"
    if usdt_spend > usdt_avail + 1e-6:
        return False, f"ناکافی بیلنس! دستیاب بیلنس صرف ${usdt_avail:.2f} ہے۔"

    otype = str(order_type).strip().upper()
    live_p = get_live_spot_price(symbol, exchange)
    if live_p <= 0:
        return False, f"{exchange} پر {symbol}/USDT کی لائیو قیمت موصول نہیں ہو سکی۔"

    now_iso = datetime.now(timezone.utc).isoformat()
    oid = f"SIM-{int(time.time())}-{u_clean[:4]}"
    fee_u = round(usdt_spend * FEE_RATE, 4)
    net_usdt = usdt_spend - fee_u

    if otype == "MARKET":
        qty = net_usdt / live_p
        row = {
            "order_id": oid, "username": u_clean, "exchange": exchange, "symbol": symbol.upper(),
            "side": "BUY", "order_type": "MARKET", "limit_price": str(live_p), "exec_price": str(live_p),
            "qty": f"{qty:.6f}", "usdt_amount": f"{usdt_spend:.4f}", "fee_usdt": str(fee_u),
            "status": "FILLED", "created_at": now_iso, "filled_at": now_iso, "note": "Instant Market Buy",
        }
        _set_user_wallet(u_clean, usdt_avail - usdt_spend)
        msg = f"✅ Market Buy مکمل: {qty:.4f} {symbol} @ ${live_p:,.4f} (فیس ${fee_u:.2f})"
    else:
        if limit_price <= 0 or limit_price >= live_p:
            return False, f"Limit Buy قیمت موجودہ قیمت (${live_p:,.4f}) سے کم ہونی چاہیے۔"
        qty = net_usdt / limit_price
        row = {
            "order_id": oid, "username": u_clean, "exchange": exchange, "symbol": symbol.upper(),
            "side": "BUY", "order_type": "LIMIT", "limit_price": str(limit_price), "exec_price": "",
            "qty": f"{qty:.6f}", "usdt_amount": f"{usdt_spend:.4f}", "fee_usdt": str(fee_u),
            "status": "OPEN", "created_at": now_iso, "filled_at": "", "note": "Pending Limit Buy",
        }
        _set_user_wallet(u_clean, usdt_avail - usdt_spend)
        msg = f"⏳ Limit Buy آرڈر لگ گیا: {qty:.4f} {symbol} @ ${limit_price:,.4f}"

    df_all = load_sim_orders()
    df_all = pd.DataFrame([row]) if df_all.empty else pd.concat([df_all, pd.DataFrame([row])], ignore_index=True)
    _save_sim_orders(df_all)
    return True, msg

def place_sell_order(username, exchange, symbol, order_type, sell_qty, target_price=0.0):
    u_clean = str(username or "").strip().lower()
    usdt_avail, _, holdings, _ = get_user_portfolio(u_clean)
    key = (exchange, symbol.upper())
    h = holdings.get(key)
    if not h or sell_qty <= 0 or sell_qty > h["avail_qty"] + 1e-6:
        return False, "فروخت کے لیے دستیاب کوائنز ناکافی ہیں۔"

    otype = str(order_type).strip().upper()
    live_p = get_live_spot_price(symbol, exchange)
    if live_p <= 0:
        return False, f"{exchange} پر {symbol}/USDT کی لائیو قیمت موصول نہیں ہو سکی۔"

    now_iso = datetime.now(timezone.utc).isoformat()
    oid = f"SIM-{int(time.time())}-{u_clean[:4]}"

    if otype == "MARKET":
        gross_u = sell_qty * live_p
        fee_u = round(gross_u * FEE_RATE, 4)
        net_u = gross_u - fee_u
        pnl_u = net_u - (sell_qty * h["avg_buy"])
        row = {
            "order_id": oid, "username": u_clean, "exchange": exchange, "symbol": symbol.upper(),
            "side": "SELL", "order_type": "MARKET", "limit_price": str(live_p), "exec_price": str(live_p),
            "qty": f"{sell_qty:.6f}", "usdt_amount": f"{net_u:.4f}", "fee_usdt": str(fee_u),
            "status": "FILLED", "created_at": now_iso, "filled_at": now_iso, "note": f"PnL: ${pnl_u:+.2f}",
        }
        _set_user_wallet(u_clean, usdt_avail + net_u)
        msg = f"✅ Market Sell مکمل: {sell_qty:.4f} {symbol} @ ${live_p:,.4f} | Net PnL: ${pnl_u:+.2f}"
    else:
        if target_price <= 0:
            return False, "درست ہدف یا اسٹاپ قیمت درج کریں۔"
        if otype == "LIMIT" and target_price <= live_p:
            return False, f"Limit Sell قیمت موجودہ قیمت (${live_p:,.4f}) سے اوپر ہونی چاہیے۔"
        if otype == "STOP_LOSS" and target_price >= live_p:
            return False, f"Stop-Loss قیمت موجودہ قیمت (${live_p:,.4f}) سے نیچے ہونی چاہیے۔"
        est_u = sell_qty * target_price * (1.0 - FEE_RATE)
        row = {
            "order_id": oid, "username": u_clean, "exchange": exchange, "symbol": symbol.upper(),
            "side": "SELL", "order_type": otype, "limit_price": str(target_price), "exec_price": "",
            "qty": f"{sell_qty:.6f}", "usdt_amount": f"{est_u:.4f}", "fee_usdt": "0",
            "status": "OPEN", "created_at": now_iso, "filled_at": "", "note": f"Pending {otype}",
        }
        msg = f"⏳ {otype} سیل آرڈر لگ گیا: {sell_qty:.4f} {symbol} @ ${target_price:,.4f}"

    df_all = load_sim_orders()
    df_all = pd.DataFrame([row]) if df_all.empty else pd.concat([df_all, pd.DataFrame([row])], ignore_index=True)
    _save_sim_orders(df_all)
    return True, msg

def sync_open_sim_orders(username):
    u_clean = str(username or "").strip().lower()
    df_all = load_sim_orders()
    if df_all.empty:
        return 0
    open_mask = (df_all["username"].astype(str).str.strip().str.lower() == u_clean) & (df_all["status"].astype(str).str.upper() == "OPEN")
    if not open_mask.any():
        return 0

    filled_cnt = 0
    now_iso = datetime.now(timezone.utc).isoformat()
    price_cache = {}
    usdt_avail, _, _, _ = get_user_portfolio(u_clean)

    for idx in df_all[open_mask].index:
        r = df_all.loc[idx]
        pair = (str(r["exchange"]).strip(), str(r["symbol"]).strip().upper())
        if pair not in price_cache:
            price_cache[pair] = get_live_spot_price(pair[1], pair[0])
        lp = price_cache[pair]
        if lp <= 0:
            continue
        side = str(r["side"]).upper()
        otype = str(r["order_type"]).upper()
        lim = float(r["limit_price"] or 0.0)
        qty = float(r["qty"] or 0.0)

        triggered = False
        if side == "BUY" and otype == "LIMIT" and lp <= lim:
            triggered = True
        elif side == "SELL" and otype == "LIMIT" and lp >= lim:
            triggered = True
        elif side == "SELL" and otype == "STOP_LOSS" and lp <= lim:
            triggered = True

        if triggered:
            df_all.at[idx, "status"] = "FILLED"
            df_all.at[idx, "exec_price"] = str(lim)
            df_all.at[idx, "filled_at"] = now_iso
            filled_cnt += 1
            if side == "SELL":
                net_u = qty * lim * (1.0 - FEE_RATE)
                df_all.at[idx, "usdt_amount"] = f"{net_u:.4f}"
                usdt_avail += net_u
                _set_user_wallet(u_clean, usdt_avail)

    if filled_cnt > 0:
        _save_sim_orders(df_all)
    return filled_cnt

def cancel_sim_order(username, order_id):
    u_clean = str(username or "").strip().lower()
    df_all = load_sim_orders()
    if df_all.empty:
        return False, "کوئی آرڈر موجود نہیں۔"
    mask = (df_all["username"].astype(str).str.strip().str.lower() == u_clean) & (df_all["order_id"].astype(str).str.strip() == str(order_id).strip()) & (df_all["status"].astype(str).str.upper() == "OPEN")
    if not mask.any():
        return False, "یہ آرڈر اب منسوخ نہیں ہو سکتا۔"
    idx = df_all[mask].index[0]
    side = str(df_all.at[idx, "side"]).upper()
    amt = float(df_all.at[idx, "usdt_amount"] or 0.0)
    df_all.at[idx, "status"] = "CANCELLED"
    _save_sim_orders(df_all)
    if side == "BUY" and amt > 0:
        usdt_avail, _, _, _ = get_user_portfolio(u_clean)
        _set_user_wallet(u_clean, usdt_avail + amt)
    return True, "آرڈر منسوخ کر دیا گیا اور رقم/کوائنز واپس دستیاب ہو گئے۔"
