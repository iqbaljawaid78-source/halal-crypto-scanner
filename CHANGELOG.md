# CHANGELOG — Shariah Quant Terminal (`v3-20261219` / `eval_version: v3-be`)

## Round 2 Fixes

### 1. 1h Volume Recording Columns (`engine.py`, `paper_store.py`)
* **Files Changed:** `engine.py`, `paper_store.py`
* **Exact Rules & Thresholds:**
  * Added `vol_ratio_1h` (last closed 1h volume divided by the median of the previous 24 closed hourly volumes: `h1_closed['volume'].iloc[-1] / h1_closed['volume'].iloc[-25:-1].median()`) and `vol_pct_1h` (percentage of the previous 72 closed hourly volumes strictly below the last closed 1h volume: `(h1_closed['volume'].iloc[-73:-1] < last_1h_vol).mean() * 100.0`).
  * Recorded both columns in `paper_trades.csv` for every new trade across all sources.
  * **Score & Filter Isolation:** Neither `vol_ratio_1h` nor `vol_pct_1h` is used in scoring, tiers, or entry filters; existing `vol_ratio` (15m closed volume vs 20-bar mean) remains unchanged.
  * **Correction Note:** Removed the prior 20-coin comparison table from the report because historical `paper_trades.csv` rows did not store 1h volume data.

### 2. Logging Caps, Per-`(coin, source)` Cooldown, Parallel Refresh & Audit Exclusion (`app.py`, `paper_store.py`, `audit_view.py`)
* **Files Changed:** `app.py`, `paper_store.py`, `audit_view.py`
* **Exact Rules & Thresholds:**
  * **Per-`(coin, source)` 4h Cooldown:** Enforced the `14400`-second (4-hour) cooldown per `(symbol, source)` pair in `paper_store.add_trade` (`df[(df["symbol"] == sig["symbol"]) & (df["source"] == source)]`).
  * **Scan Logging Caps:** Actionable setups capped at `10` (`[:10]`); `shadow` setups (`score >= 2` and `actionable == False`, sorted descending by `(score, pct)`) capped at `15` (`[:15]`); `CTRL` random baseline sample capped at `10` (`random.sample(live_results, min(10, len(live_results)))`).
  * **Parallel Trade Refresh:** Updated `paper_store.refresh_open_trades` to fetch 5m candles once per unique `(symbol, exchange)` pair in parallel via `ThreadPoolExecutor(max_workers=8)` and reuse fetched candles across all open trades for that symbol (~`1.5s–3.5s` for 100 open trades across ~25–40 unique symbols, or ~`5s–7s` if all 100 symbols are unique).
  * **Audit Headline Isolation:** Excluded `shadow` and `CTRL` rows from `Overall Summary`, top charts, and Bullish/Bearish strategy rows in `audit_view.py`; displayed `Shadow (Score >= 2, Rejected)` and `CTRL (10 Random Baseline)` only in their own rows in the Category & Control Audit table.
  * **Scan Diagnostics & Compatibility:** `analyze_coin` returns structured dicts with `status_type` (`"dead"`, `"new listing"`, `"failed"`) and `dead_reason`. `app.py` filters `live_results = [r for r in results if not r.get('dead')]` before sorting, table rendering, Lite mode, and Top Movers, and displays `Scanned | Dead | New Listing | Failed` counts with an expander for failed coins.

### 3. BTC Guard Fail-Closed & Data Layer Caching (`engine.py`)
* **Files Changed:** `engine.py`
* **Exact Rules & Thresholds:**
  * Cached `check_btc_guard(exch)` with `@st.cache_data(ttl=60)` and enforced **fail-closed** behavior (`btc_safe=False`, entries locked) whenever BTC 1h or 4h feed data is unavailable (`< 35` candles).
  * Added timeframe kline caching (`15m`/`30m`: `300s`, `1h`: `600s`, `4h`: `1800s`, `1d`: `21600s`), 2-retry exponential backoff (`_get_with_retry`), HTTP `429` rate-limit classification, and explicit error reasons (`"new listing"`, `"no feed"`, `"api error"`, `"rate limited"`).

### 4. Consistent RSI Edge-Case Handling (`engine.py`, `relative_strength.py`)
* **Files Changed:** `engine.py`, `relative_strength.py`
* **Exact Rules:** Unified Wilder RSI(14) edge cases across both modules: when both average gain and average loss are `0.0`, return `50.0`; when average loss is `0.0` (and gain `> 0`), return `100.0`.

### 5. Requirements & Cloud Settings (`requirements.txt`, `app.py`, `.gitignore`)
* **Exact Status:** Left `requirements.txt` untouched pending installation log output; confirmed hard-coded credentials are removed and authentication reads `APP_USER` and `APP_PASS` from `st.secrets` using `hmac.compare_digest` with a 300-second lockout after 5 failed attempts.

---

## Round 1 Summary (`v3-20261219` / `eval_version: v3-be`)
* **Versions & Columns:** `MODEL_VERSION = "v3-20261219"`, `EVAL_VERSION = "v3-be"`, added `eval_version`, `scan_id`, `passed_filters`, `filter_reason`, `flags`, `rsi_15m`, `adx_1h`, `atr1h_pct` to `paper_trades.csv`, plus `model_version` filter in `audit_view.py`.
* **Momentum Split:** Preserved `MOM` (`1.5%` max SL, `1.0%` net target), added `MOM2` (`1.0%` max SL, `1.2%` net target), and labelled `RSI >= 58` candidates `MOM-F` (`not a confirmed signal`).
* **Halal List & Copy:** Restored original 218-ticker `HALAL_COINS_LIST` verbatim; updated `simple_view.py` disclaimers and `top_movers.py` Urdu labels.
* **Break-Even & Charts:** Implemented `BE` status with `0.05%` slippage and same-candle check on `T1` touch; added `#2e7d32`/`#c62828`/`#9e9e9e` chart colours and dual win rates (`TP vs SL` and `Incl. Exp/BE`).
### 6. Pinned Dependencies (`requirements.txt`)
* **Files Changed:** `requirements.txt`
* **Exact Versions Pinned from Streamlit Cloud Install Log (`Python 3.14.11`):**
  * `streamlit==1.68.0`
  * `pandas==3.1.2`
  * `numpy==2.5.5`
  * `requests==2.34.2`
