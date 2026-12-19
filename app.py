import streamlit as st
import requests
import pandas as pd
import time
import hmac
from concurrent.futures import ThreadPoolExecutor, as_completed
from engine import get_active_symbols, check_btc_guard, analyze_coin
from ui_layout import HALAL_COINS_LIST, apply_theme, render_ticker, render_kpis
from helpers import fmt_price
from signal_card import render_signal_view
from paper_ui import render_paper_tab
import paper_store as ps
import relative_strength as rs
from rs_ui import render_rs_tab
from market_health import normalize_1h
from top_movers import render_top_movers_tab
from momentum_guard import apply_momentum_safeguards
from simple_view import render_simple_mode

st.set_page_config(page_title="Shariah Quant Terminal", page_icon="◈", layout="wide")
apply_theme()

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "login_attempts" not in st.session_state:
    st.session_state.login_attempts = 0
if "lock_until" not in st.session_state:
    st.session_state.lock_until = 0.0
if "last_signals" not in st.session_state:
    st.session_state.last_signals = []
if "rs_results" not in st.session_state:
    st.session_state.rs_results = []
if "last_scan_id" not in st.session_state:
    st.session_state.last_scan_id = ""

def _verify_credentials(u_in, p_in):
    try:
        expected_u = str(st.secrets["APP_USER"])
        expected_p = str(st.secrets["APP_PASS"])
    except Exception:
        return None
    u_ok = hmac.compare_digest(str(u_in).encode("utf-8"), expected_u.encode("utf-8"))
    p_ok = hmac.compare_digest(str(p_in).encode("utf-8"), expected_p.encode("utf-8"))
    return bool(u_ok and p_ok)

if not st.session_state.authenticated:
    c1, c2, c3 = st.columns([1, 1.1, 1])
    with c2:
        with st.container(border=True):
            st.markdown("### ◈ SHARIAH QUANT TERMINAL")
            st.caption("Institutional Multi-Timeframe Scanner & Risk Engine")
            now_ts = time.time()
            if now_ts < st.session_state.lock_until:
                rem = int(st.session_state.lock_until - now_ts)
                st.error(f"Too many failed attempts. Locked for {rem}s.")
                st.stop()
            user = st.text_input("Operator ID")
            pwd = st.text_input("Access Key", type="password")
            if st.button("Sign In", use_container_width=True, type="primary"):
                res = _verify_credentials(user, pwd)
                if res is None:
                    st.error("APP_USER / APP_PASS missing in st.secrets.")
                elif res:
                    st.session_state.authenticated = True
                    st.session_state.login_attempts = 0
                    st.rerun()
                else:
                    st.session_state.login_attempts += 1
                    if st.session_state.login_attempts >= 5:
                        st.session_state.lock_until = time.time() + 300
                        st.session_state.login_attempts = 0
                        st.error("5 wrong tries. Locked for 5 minutes.")
                    else:
                        st.error(f"Invalid credentials ({st.session_state.login_attempts}/5).")
    st.stop()

def send_ntfy(topic, title, message):
    if topic.strip():
        try:
            requests.post("https://" + "ntfy.sh/" + topic.strip(), data=message.encode('utf-8'), headers={"Title": title})
        except:
            pass

def clean_cell(val):
    if val is None or str(val).strip() in ("", "None", "nan", "NaN"):
        return "—"
    return str(val)

with st.sidebar:
    st.markdown("### ◈ TERMINAL CONTROLS")
    if st.button("Sign Out", use_container_width=True):
        st.session_state.authenticated = False
        st.rerun()
    st.divider()
    exchange = st.selectbox("Exchange Feed", ["Binance", "KuCoin", "MEXC"])
    coins_input = st.text_area("Shariah Watchlist", value=HALAL_COINS_LIST, height=110)
    st.divider()
    st.caption("💸 Round-Trip Fee % per Exchange")
    f_bin = st.number_input("Binance Fee (%)", 0.0, 2.0, 0.20, 0.01)
    f_kuc = st.number_input("KuCoin Fee (%)", 0.0, 2.0, 0.20, 0.01)
    f_mex = st.number_input("MEXC Fee (%)", 0.0, 2.0, 0.00, 0.01)
    fee_map = {"Binance": f_bin, "KuCoin": f_kuc, "MEXC": f_mex}
    total_fee = fee_map[exchange] / 100

    target_t2_net = st.slider("Target 2 Net Profit (%)", 1.0, 6.0, 2.0, 0.2) / 100
    target_t1_net = target_t2_net * 0.70
    st.caption(f"T1: +{target_t1_net*100:.2f}%  |  T2: +{target_t2_net*100:.2f}%")
    capital = st.number_input("Position Capital (USDT)", min_value=10.0, max_value=100000.0, value=100.0, step=10.0)
    st.divider()
    ntfy_topic = st.text_input("ntfy Alert Channel", placeholder="Enter topic name")
    auto_scan = st.checkbox("Auto-Scan (15m Cycle)", value=False)
    losses_today = st.number_input("Daily Stop-Loss Counter", min_value=0, max_value=5, value=0)
btc_safe, btc_status, btc_1h_df = check_btc_guard(exchange)
render_ticker(exchange, btc_status, target_t1_net, target_t2_net)

h_left, h_right = st.columns([3, 1.6])
with h_left:
    st.markdown(f"## ◈ Shariah Quant Terminal — `{exchange}`")
with h_right:
    ui_mode = st.radio(
        "View Mode",
        ["🖥️ Pro Terminal", "🌱 Simple Lite Mode"],
        horizontal=True,
        label_visibility="collapsed",
        key="app_ui_mode"
    )

if losses_today >= 2:
    st.error("CIRCUIT BREAKER ACTIVE: 2 Stop-Losses recorded today. New entries suspended.")
    st.stop()

render_kpis(btc_status, target_t1_net, target_t2_net, capital, losses_today)
st.write("")

def _execute_watchlist_scan():
    t0 = time.time()
    scan_id = f"{exchange}-{int(t0)}"
    raw_list = list(dict.fromkeys([c.strip().upper() for c in coins_input.split(",") if c.strip()]))
    active_map = get_active_symbols(exchange)
    scan_list = [c for c in raw_list if c in active_map] if active_map else raw_list

    results = []
    with st.spinner(f"Scanning {len(scan_list)} liquid Shariah pairs on {exchange}..."):
        with ThreadPoolExecutor(max_workers=16) as ex:
            futs = [ex.submit(analyze_coin, c, exchange, btc_safe, total_fee, target_t1_net, target_t2_net, capital, active_map.get(c, 0)) for c in scan_list]
            for f in as_completed(futs):
                res_item = f.result()
                if res_item:
                    res_item["scan_id"] = scan_id
                    if res_item.get('is_momentum'):
                        res_item = apply_momentum_safeguards(res_item, total_fee * 100, df_15m=res_item.get('m15_df'), rsi_15m=res_item.get('rsi_15m'))
                    results.append(res_item)

    if results:
        dead_list = [r for r in results if r.get('dead')]
        live_results = [r for r in results if not r.get('dead')]
        live_results.sort(key=lambda x: (x.get('is_momentum', False), x['score'], x['pct'], x['q_vol']), reverse=True)
        st.session_state.last_signals = live_results
        st.session_state.last_dead = dead_list
        st.session_state.last_scan_sec = round(time.time() - t0, 2)
        st.session_state.last_scan_id = scan_id

        if btc_1h_df is not None and len(btc_1h_df) >= 61:
            btc_closed = normalize_1h(btc_1h_df.iloc[:-1])
            coin_frames = {r['symbol']: r['h1_closed'] for r in live_results if 'h1_closed' in r and len(r['h1_closed']) >= 60}
            st.session_state.rs_results = rs.scan(coin_frames, btc_closed)

override_btc = False
if not btc_safe:
    st.warning("⚠️ BTC Guard is BEARISH: Trade entries are locked.")
    override_btc = st.checkbox("Override BTC Guard & show entry prices anyway (At your own risk)", key="global_override_btc")

if ui_mode == "🌱 Simple Lite Mode":
    if st.button(f"🔍 تازہ مارکیٹ اسکین چلائیں ({exchange})", type="primary", use_container_width=True, key="simple_scan_btn") or auto_scan:
        _execute_watchlist_scan()
        if auto_scan:
            time.sleep(900)
            st.rerun()

    render_simple_mode(
        st.session_state.last_signals,
        exchange_name=exchange,
        btc_safe=btc_safe,
        btc_status=btc_status,
        capital=capital,
        fee_pct=total_fee * 100,
        override_btc=override_btc
    )
    st.stop()
# CHANGELOG — Shariah Quant Terminal (`v3-20261219` / `eval_version: v3-be`)

## 1. Versions & Logging (`engine.py`, `paper_store.py`, `top_movers.py`, `app.py`, `audit_view.py`)
* **Files Changed:** `engine.py`, `paper_store.py`, `top_movers.py`, `app.py`, `audit_view.py`
* **Exact Rules & Thresholds:**
  * Set `MODEL_VERSION = "v3-20261219"` in `engine.py` and imported it into `paper_store.py` and `top_movers.py` (removed hard-coded `"v2-closed-candles"`).
  * Added 6 columns to `paper_trades.csv` (`COLS` in `paper_store.py`): `eval_version`, `scan_id`, `flags`, `rsi_15m`, `adx_1h`, and `atr1h_pct` (alongside existing `vol_ratio`).
  * Preserved all existing rows' `model_version` values (`v1-live-candle`, `v2-closed-candles`).
  * Added a `model_version` selector in `audit_view.py` (`key="audit_model_ver_filter"`) so different model versions are audited separately and never pooled silently.
* **What Was NOT Done & Why:** Did not backfill `rsi_15m`, `adx_1h`, or `atr1h_pct` on historical CSV rows because raw candle snapshots at entry time were not stored.
* **Assumptions:** `scan_id` (`{exchange}-{unix_ts}`) uniquely groups trades originating from the same scan cycle.

## 2. Momentum Rules & Sequence — Item (b) (`engine.py`, `paper_ui.py`)
* **Files Changed:** `engine.py`, `paper_ui.py`
* **Exact Rules & Ordering:**
  * Restored `source="MOM"` to its original rule: `sl` up to `1.5%` (`safe_sl` clamp) and `mom_t1 = live_entry * (1 + 0.01 + total_fee)` (`+1.0%` net target).
  * Added `source="MOM2"` with `mom2_sl = live_entry * (1 - min(sl_pct, 1.0) / 100.0)` (max `1.0%` SL) and `mom2_t1 = live_entry * (1 + 0.012 + total_fee)` (`+1.2%` net target).
  * Removed any claim that a `50%` win rate is profitable on `MOM2` (at `1.2%` reward vs `1.0%` SL + fee + `0.05%` slippage, `50%` is approximately break-even).
  * Confirmed momentum signals (`65.0 <= rsi15 <= 80.0`, `65.0 <= rsi1h <= 80.0`, `vol_ratio >= 2.0`, `c15 > e20_15`, `c1h > e20_1h`, `wick_ok`) are sorted by `(rsi_15m > 70.0, abs(rsi_15m - 65.0), -vol_ratio)` so fresh breakouts near `65.0` appear first.
  * Unconfirmed building-momentum candidates (`rsi_15m >= 58.0` and `vol_ratio >= 1.2`) log under `source="MOM-F"` and are explicitly labelled `"not a confirmed signal"`.
* **What Was NOT Done & Why:** Did not auto-log `MOM-F` or `MOM2` during background scans so unvalidated rules require manual practice-trade selection.

## 3. Halal Watchlist Restoration (`ui_layout.py`)
* **Files Changed:** `ui_layout.py`
* **Exact Rules:**
  * Restored the original 205-ticker `HALAL_COINS_LIST` verbatim and removed unapproved additions (`FORM`, `LUMIA`, `POLYX`, `SLF`).
  * Added `REMOVED_COINS = ()` placeholder; no tickers are moved or deleted without explicit user approval.
* **Correction Note:** In the prior audit note, the removed-ticker count was misstated as 48 instead of 43, and `LPT` was not removed from the list (it remains active on MEXC with 51 candles in `paper_trades.csv`).

## 4. Simple Lite Mode Copy & Disclaimers (`simple_view.py`)
* **Files Changed:** `simple_view.py`
* **Exact Text Used:**
  * Removed all occurrences of `"safe"`, `"recover losses"`, and `"advice"`.
  * Top and bottom caption: `سیکھنے اور پریکٹس کے لیے سادہ اسکرین۔ یہ سرمایہ کاری کا مشورہ نہیں اور کسی منافع کی ضمانت نہیں۔`
  * Good market banner: `مارکیٹ کی حالت بہتر ہے۔ نیچے پریکٹس کے لیے سیٹ اپ دیکھیں۔`
  * Weak market banner: `مارکیٹ کمزور ہے۔ آج نئے پریکٹس ٹریڈ سے پرہیز کریں۔`
  * Empty filter message: `اس وقت فلٹر کے مطابق کوئی سیٹ اپ موجود نہیں۔`
  * Section heading: `منتخب سیٹ اپس (صرف پریکٹس)` and card note prefix `نوٹ:`.

## 5. Audit Chart Colours & Dual Win Rates (`audit_view.py`)
* **Files Changed:** `audit_view.py`
* **Exact Rules:**
  * Applied `color=["#2e7d32", "#c62828", "#9e9e9e"]` (`TP` green, `SL` red, `EXPIRED` gray) to both the overall `st.bar_chart` and the per-coin `st.bar_chart`.
  * Displayed two explicit win rates: `Win Rate (TP vs SL)` (`TP / (TP + SL)`) and `Win Rate (Incl. Exp)` (`TP / Total Closed`, counting `EXPIRED` and `BE` as non-wins).

## 6. Break-Even Exit Rule (`paper_engine.py`)
* **Files Changed:** `paper_engine.py`
* **Exact Rules & Thresholds:**
  * Set `EVAL_VERSION = "v3-be"` written to `eval_version` on every evaluated row.
  * Once `T1` is touched (`c["h"] >= t1`), `t1_status` becomes `"TP"`, `be_armed = True`, and `active_sl` updates to `be_sl = entry * (1 + fee / 100.0)`.
  * Checked `c["l"] <= active_sl` conservatively inside the same 5m candle where `T1` was touched.
  * Labelled break-even exits `"BE"` (not `"SL"`) and applied the same `slip_pct = 0.05` (`0.05%`) slippage (`exec_sl = active_sl * (1 - slip_pct / 100.0)`).

## 7. Claims & Bearish Filter Audit Corrections — Item (a) (`engine.py`, `simple_view.py`, `CHANGELOG.md`)
* **Files Changed:** `engine.py`, `simple_view.py`, `CHANGELOG.md`
* **Exact Rules & Corrections:**
  * Bearish filter (`btc_safe == False`): `bearish_smart_ok = bool((score >= 4) and (vol_ratio >= 2.0) and (adx1h >= 25.0) and (c1h > e20_1h) and wick_ok)`.
  * Tested on **16 closed `BEARISH` trades** in `paper_trades.csv` (`2 TP / 8 SL / 6 EXPIRED`, realized net PnL **`-8.38 USDT`**). No `"80% target hit"` guarantee is claimed or implemented.
  * Renamed `"🚀 >2% Runner"` to `"Strong trend (unvalidated)"` and hid the badge whenever `score < 3`.

## 8. Security & Secrets — Items (c) & (d) (`app.py`, `.gitignore`)
* **Files Changed:** `app.py`, `.gitignore`
* **Exact Implementation:**
  * Removed hard-coded credentials from `app.py`; credentials are now read from `st.secrets["APP_USER"]` and `st.secrets["APP_PASS"]` and compared using `hmac.compare_digest`.
  * Added brute-force lockout (`login_attempts >= 5` locks sign-in for `300` seconds / 5 minutes).
  * Added `.gitignore` excluding `.streamlit/secrets.toml`.
  * Confirmed: **no** exchange API keys, **no** order-placement code, **no** new dependencies, and **no** passwords, tokens, or `ntfy` topics appear in any file.

## 9. Urdu/English Label Ordering & Stale-Candle Message (`top_movers.py`, `market_health.py`)
* **Files Changed:** `top_movers.py`, `market_health.py`
* **Exact Changes:**
  * Removed mixed English words inside Urdu labels in `top_movers.py` (`🕒 آخری ریفریش (پاکستان وقت):` and `⚠️ خطرے کے نشان والے کوائنز پر پریکٹس ٹریڈ کی اجازت دیں`).
  * Updated `market_health.dead_reason()` stale-feed message to `"stale / no recent trades (<N>h old)"`.
