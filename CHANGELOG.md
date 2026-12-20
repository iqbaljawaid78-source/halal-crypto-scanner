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
