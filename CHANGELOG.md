## 2026-12-29 — Experimental Arm `feed_room` (`order=room_v1`), Apps Script Watchdog & Rules Epoch `v3c`
- **New Experimental Arm `feed_room` (`order=room_v1`) Registered & Frozen (2026-12-29):**
  - Candidates: all scanned live coins (`live_results`).
  - Gates (frozen hypotheses from prior data; must not be tuned until >= 30 six-hour blocks exist after 2026-12-29): `atr1h_pct >= 1.2`, `hi24_dist_pct >= 2.5`, `vol_ratio_1h <= 1.6`, `rsi_15m <= 68.0`.
  - Ordering & Logging: sorted by `hi24_dist_pct` desc, then `atr1h_pct` desc; up to 5 per scan, `source="feed_room"`, `flags="order=room_v1;room_rank_X"`, 4h cooldown per `(symbol, source, order_tag)`, deduplicated per scan.
  - Evaluation rule: evaluated ONLY on rows opened after `2026-12-29T00:00:00Z`, strictly via same-hour Excess T1 R over `CTRL` (95% t-interval per 6h block, split by BTC tier group).
- **Apps Script Watchdog (`Code.gs`):**
  - Note: A workflow-based "fail red" watchdog cannot alert when the external trigger itself is dead; Apps Script now validates the constructed GitHub dispatch URL, retries twice (`60s` apart), emails on non-2xx responses via `MailApp`, and checks the `scans` tab (`SpreadsheetApp`, read-only) to email once per 6h if the last `cron` row is older than 2 hours.
- **Dependencies & BTC Tier Config:**
  - Streamlit Cloud uses `requirements.txt`; `run_cron` workflow uses `requirements-cron.txt` (with fallback to `pandas numpy requests gspread google-auth`) because `numpy==2.5.5` requires Python >= 3.12 while the runner uses Python 3.11.
  - Added `BTC_TIER_PROFILE` (`"live"` vs `"approved"`) in `engine.py` without changing live behavior; switching to `"approved"` will set `rules_epoch = "v3d"`.
Round 7 Step 1B — Experimental Freshness Ordering (fresh_v1), 15m/1h Logging Columns & A/B Cohort Pre-Registration
Files Changed: engine.py, paper_store.py, feed_builder.py, scan_runner.py, paper_ui.py, .github/scripts/run_cron.py, test_feed_step1.py, .github/workflows/refresh_trades.yml, .github/workflows/import_history.yml, helpers.py, CHANGELOG.md
Exact Changes:
1. New Candle-Derived Logging Columns (zero extra API calls): Added rsi_15m_slope3, rsi_1h, ema20_dist_15m_pct, chg_24h_pct, hi24_dist_pct, and candles_since_rsi65_cross to engine.py and paper_store.py schema.
2. Experimental Freshness Ordering ("ترتیب: تازگی (تجرباتی)" / FRESH_V1_CONFIG): Added editable thresholds (atr1h_pct >= 1.2, rsi_15m <= 68, ema20_dist_15m_pct <= 1.5, rsi_15m_slope3 >= 0) with category-specific fresh-first sorting across momentum (candles_since_rsi65_cross <= 3 asc, ema20_dist asc, vol_ratio_1h desc), watchlist (ema20_dist asc, RSI 52-62 lower first, pts desc), RS (rs24 in [+1%, +5%], rs6 >= +0.5%, rs6 desc), and top_movers (chg_24h in [+1.5%, +8%], clean flags, ema20_dist asc, vol_ratio_1h desc). Also updated Practice "Building Momentum (RSI >= 58)" to sort rising lowest-RSI-above-58 first.
3. A/B Logging & Sheet Row-Growth Estimate: Logs fresh_v1 top 3 per category as source="feed" (flags="order=fresh_v1;...") and old ordering top 3 as source="feed_old" (flags="order=old;..."), deduplicated per coin per scan; capped shadow at 8 rows. Updated hourly row-growth estimate: up to ~35–42 rows/hour max (~850–1,000 rows/day, ~25,000–30,000 rows/month before 4h cooldown deduplication, typically ~18–26 rows/hour in live runs).
4. Pre-Registered Evaluation Protocol: Evaluate fresh_v1 vs old vs CTRL by R-multiple (T1 R and T2 R), win rate, and two-sided 95% Student's t confidence interval over N = distinct 6-hour UTC blocks per (category, btc_tier_group). Keep the old ordering as the default display until N >= 30 distinct 6h blocks per (category, tier group); until then, show both labelled.
5. External Hourly Trigger & History Import: Moved cron scheduling out of refresh_trades.yml to an external Google Apps Script hourly workflow_dispatch trigger, hardened fmt_price() for string inputs, and added one-time non-overwriting import_history.yml workflow.
Round 7 Step 1 Review Fixes — RS 1h Index Alignment, Row Breakdown & Schedule Update
Files Changed: feed_builder.py, paper_store.py, scan_runner.py, .github/scripts/run_cron.py, test_feed_step1.py, .github/workflows/refresh_trades.yml, CHANGELOG.md
Exact Changes:
Normalized coin 1h closed candle frames via normalize_1h() in feed_builder.py so DatetimeIndex aligns with btc_closed in relative_strength.scan() without extra API calls, filtering strictly on RS >= 4/5 (and bearish_smart_ok outside BULLISH).
Added add_trades_batch_detailed() in paper_store.py and per-source NewRowsLogged breakdown logging in scan_runner.py / run_cron.py (actionable, shadow, CTRL, feed, feed_rest, skipped_cooldown). Note: Step 2 feed and feed_rest cohort logging (ranks 1–3 as feed, ranks 4–6 as feed_rest) was started early alongside Step 1 batch logging.
Prevented duplicated summary lines in step_summary() via single-block flushed output, added Case 5 offline RS wiring test in test_feed_step1.py, and updated .github/workflows/refresh_trades.yml schedule to "17 * * * *" plus 3-hourly backup ("47 */3 * * *") with if: ${{ !cancelled() }}.
## Round 7 — Mobile Filtered Candidates Feed ("آج کے امیدوار (فلٹر کے مطابق)") & Cron Hardening

### 1. Decoupled Cron Script, Dual Schedule & Heartbeat (`.github/scripts/run_cron.py`, `.github/workflows/refresh_trades.yml`, `paper_store.py`, `app.py`)
* **Files Changed:** `.github/scripts/run_cron.py`, `.github/workflows/refresh_trades.yml`, `paper_store.py`, `app.py`
* **Exact Changes:**
  * Extracted inline YAML script into `.github/scripts/run_cron.py` with `python -m py_compile` and `test_feed_step1.py` offline synthetic validation as the first workflow step.
  * Split cron into three independent steps (`--step refresh`, `--step scan`, `--step summary`) with `if: always()` so scans and `scans`-tab logging always execute even if trade refresh encounters issues, while still failing red at the final gatekeeper step on any real error or `>120s` runtime.
  * Updated schedule to `"17,47 * * * *"` with a 40-minute idempotency guard (`get_last_cron_scan_age_hours()`) to prevent dropped hours while staying well below the 1,500 billed minutes/month budget.
  * Added Pro sidebar heartbeat (`last cron scan: X hours ago`, red alert when `> 2.0h`).

### 2. Ranked Candidates Engine & Precomputed `category_stats` (`feed_builder.py`, `scan_runner.py`, `paper_store.py`)
* **Files Changed:** `feed_builder.py`, `scan_runner.py`, `paper_store.py`
* **Exact Rules:**
  * `FEED_RANK_CONFIG["DATA_REORDER_ENABLED"] = False` (no automated reordering code active in v1; order is rule-based per `btc_tier` with `vol_ratio_1h` tie-breaks and zero cross-category `pts` comparison).
  * `category_stats` is computed **strictly from closed `source="feed"` rows** (grouped by `feed_cat_<name>`) matched against `source="CTRL"` in the **same 6-hour UTC block** (`00-05`, `06-11`, `12-17`, `18-23` UTC) and **same tier group** (`BULLISH`, `TIER1_MILD`, `TIER2_SEVERE`), using two-sided 95% Student's `t` critical values for `N - 1` degrees of freedom (`MIN_SAMPLE_N = 30` distinct 6h blocks). Empty cells display `"evidence insufficient"`.
  * Logged top ranks `1–3` per category as `source="feed"` and ranks `4–6` as `source="feed_rest"` (with `flags="feed_cat_<name>;feed_rank_<n>"` and independent 4h `(coin, source)` cooldowns); reduced `shadow` cap to `10` per scan. Measured rows/hour will be recorded here after two weeks of live operation.

### 3. Mobile Filtered Feed & Audit Cohort Comparison (`mobile_view.py`, `audit_view.py`)
* **Files Changed:** `mobile_view.py`, `audit_view.py`
* **Exact Changes:**
  * Added `"🎯 آج کے امیدوار (فلٹر کے مطابق)"` at the top of `mobile_view.py` labelled `"order is by filter, not proven"`, reading only cached `latest_feed` and `category_stats` tabs, checking live spot prices only for displayed top coins (`>0.3%` drift hides entry as `"setup changed"`), marking scans `>90m` old as `"stale"`, enforcing Tier 2 dual-confirmation and Tier 3 full lock, and preserving all Mobile safety rules.
  * Added `"🎯 Feed Top-N vs Rest vs CTRL"` table in `audit_view.py` with caption `"package comparison (selection + exit rules), not selection skill"`.

## Round 6 Review Fixes — Exact `scan_id` Repair, Row-Skip Hard-Fail, Position Sizing Clarification & Sheet Growth Metrics
* **Files Changed:** `paper_store.py`, `scan_runner.py`, `paper_ui.py`, `helpers.py`, `app.py`, `audit_view.py`, `.github/workflows/refresh_trades.yml`, `CHANGELOG.md`
* **Exact Changes:**
  * **Exact `scan_id` `btc_tier` Repair & Dry Run:** `preview_repair_unknown_btc_tiers()` and `repair_unknown_btc_tiers()` backfill ONLY rows whose exact `scan_id` exists in the `scans` tab; no inference from `btc_state` is performed, leaving unmatched rows as `UNKNOWN` in their own audit group.
  * **Per-Row `ValueError` Handling & Hard-Fail:** `add_trades_batch()` catches `ValueError` per row, skips and counts invalid rows (`skipped_invalid`), continues processing valid rows in the batch, logs `SkippedInvalidRows`, and causes `.github/workflows/refresh_trades.yml` to exit non-zero (`sys.exit(1)`) when `skipped_invalid > 0`.
  * **Position Sizing Clarification & Minimum Notional:** Confirmed `"max 3 open positions"` and `"3% open risk"` are computed strictly from manual user inputs in `st.session_state` (`ps_open_positions`, `ps_open_risk_pct`), never from practice trades. Sizes below `~$10` (noted as an approximation, not an exchange rule) display `"too small"` without rounding up.
  * **What-If Equity Curve Caption:** Added `"assumes sequential trades; real drawdown can be larger because trades overlap."` to the audit What-If equity curve.
  * **Sheet Row-Growth & Capacity Accounting:** Hourly cron scans append approximately **21 rows per scan** (~**500 rows/day**, ~**15,000 rows/month**), and Google Sheets' **10,000,000-cell limit** counts **all tabs** in the spreadsheet (`Sheet1`, `scans`, and all `archive_YYYY_WW` tabs combined).
## Round 6 — `btc_tier` Enforcement, Safe Two-Step Archive, Pro Position Sizing & Audit R-Multiples

### 1. Strict `btc_tier` Propagation & Historical Repair (`paper_store.py`, `scan_runner.py`, `paper_ui.py`)
* **Files Changed:** `paper_store.py`, `scan_runner.py`, `paper_ui.py`
* **Exact Implementation:**
  * Root-caused legacy `"UNKNOWN"` / blank `btc_tier` rows to early transitions prior to `engine.py` emitting `btc_tier`.
  * Enforced strict validation in `_build_trade_row()` raising `ValueError` if a valid `btc_tier` (`BULLISH`, `TIER1_MILD`, `TIER2_SEVERE`, `TIER3_CRASH`) is missing; explicitly stamped `btc_tier` on all `actionable`, `shadow`, and `CTRL` items in `scan_runner.py`.
  * Added `repair_unknown_btc_tiers()` triggered via `🩹 Repair UNKNOWN / Blank btc_tier Rows` in `paper_ui.py` to backfill historical rows from `scans` / `btc_state`.

### 2. Non-Destructive Two-Step Weekly Archive (`paper_store.py`, `paper_ui.py`)
* **Files Changed:** `paper_store.py`, `paper_ui.py`, `.github/workflows/refresh_trades.yml`
* **Exact Implementation:**
  * Removed all automatic row deletion and 90-day Actions artifact dependencies.
  * Implemented three explicit user-controlled actions in `paper_ui.py`: (1) `preview_archive_dry_run(keep_days=7)` listing rows per `archive_YYYY_WW` tab, (2) `copy_closed_to_archive_tabs(keep_days=7)` copying closed trades (`>7d`) into `archive_YYYY_WW` tabs inside the same Google Spreadsheet, and (3) `remove_already_archived_from_main(keep_days=7)` requiring explicit checkbox confirmation after verifying rows exist in the archive tabs.

### 3. Pro-Only Risk-Based Position Sizing Calculator (`helpers.py`, `app.py`)
* **Files Changed:** `helpers.py`, `app.py`
* **Exact Rules & Constraints:**
  * Added `calc_position_size()` with default `0.5%` risk/trade (slider max `2.0%`), `3.0%` total open risk cap, max `3` open positions, `effective_stop = sl_pct + fee_pct + 0.10%` slippage, min notional (`$10`) + lot rounding, `TIER3_CRASH = $0.00`, and `TIER2_SEVERE = 0.5x`.
  * Displayed exclusively in `🖥️ Pro Terminal` under the exact label `"Calculated size at your chosen risk"` (never in copyable text, Mobile, Lite Mode, or Top Movers). Account balance and risk settings live strictly in `st.session_state` (never written to Google Sheets, CSV, or logs); practice trade schema and fixed capital remain untouched.

### 4. Computed Audit R-Multiples & What-If Equity Curve (`audit_view.py`)
* **Files Changed:** `audit_view.py`
* **Exact Implementation:**
  * Computed on-the-fly (not stored): `T1 R = t1_pnl_pct / (sl_pct + fee_pct)` and `T2 R = t2_pnl_pct / (sl_pct + fee_pct)`.
  * Added `Avg T1 R`, `Avg T2 R`, and `Max DD (T1/T2 R)` to overall summary, category breakdown, and `BTC Tier` breakdown (`Actionable`, `Shadow`, `CTRL` split), plus an optional What-If compounding equity curve at a user-selected risk %.

### 5. Hard-Fail Cron Health Checks (`.github/workflows/refresh_trades.yml`)
* **Files Changed:** `.github/workflows/refresh_trades.yml`, `CHANGELOG.md`
* **Exact Implementation:** Workflow exits non-zero (`sys.exit(1)`) if storage is not Google Sheets, if `>20%` of scanned pairs fail (`live_cnt == 0` or `fail_rate > 20%`), or if open trades exist (`open_before > 0`) but `0` are updated.
## Round 5 — Step C: Combined Hourly Headless Job, Weekly Archive & Retention
* **Files Changed:** `.github/workflows/refresh_trades.yml`, `.github/workflows/test_exchange_feeds.yml` (new), `paper_store.py`, `paper_ui.py`, `CHANGELOG.md`
* **Exact Implementation:**
  * Verified from GitHub Actions servers (`test_exchange_feeds.yml`) that Binance (`data-api.binance.vision`), KuCoin, and MEXC all return valid `1h` candles (`HTTP 200`); selected `Binance` for the headless cron scanner.
  * Consolidated scheduled automation into a single off-peak hourly workflow (`cron: "17 * * * *"`, `timeout-minutes: 10`, concurrency group `hourly-scan-and-refresh`) running open-trade refresh + headless `scan_source="cron"` scan + daily archive check (`< 2 min` total runtime to stay within GitHub's free monthly quota).
  * Configured hard failure (`sys.exit(1)`) if the exchange feed returns `0` live coins so blocked feeds never log silent empty runs.
  * Added weekly archive (`archive_YYYY_WW`) for closed trades older than 7 days, 6-week retention export (`drive_exports/*.csv` + GitHub Artifact upload) for older `shadow`/`CTRL` rows to keep the active sheet compact, and `📦 Include Archive Tabs` toggle in `paper_ui.py`.
## Round 5 — Step B: UI-Free `scan_runner.py` Refactor & Headless Cache Shim
* **Files Changed:** `cache_shim.py` (new), `scan_runner.py` (new), `engine.py`, `app.py`, `CHANGELOG.md`
* **Exact Implementation:**
  * Created `cache_shim.py` supporting both bare `@cache_data` and `@cache_data(ttl=...)` decorators without `streamlit` installed in headless environments.
  * Removed direct `streamlit` dependency from `engine.py`; verified zero `st.*` calls in headless execution path (`engine.py`, `paper_store.py`, `scan_runner.py`, `paper_engine.py`, `market_health.py`, `helpers.py`, `momentum_guard.py`).
  * Extracted watchlist scanning, batch trade logging, and `scans`-tab summary logging into `scan_runner.py`; enforced source isolation so `scan_source="app"` logs only `actionable` trades while `scan_source="cron"` logs `actionable`, `shadow`, and `CTRL`.
## Round 5 — Step A: 3-Tier BTC Bearish Protection, Hysteresis & Scans Tab

### 1. Centralized BTC Tier Configuration & Hysteresis (`engine.py`, `test_btc_tiers.py`)
* **Files Changed:** `engine.py`, `test_btc_tiers.py` (new offline unit tests)
* **Exact Rules & Thresholds:**
  * Added single configuration block `BTC_TIER_CONFIG` (`TIER2_DROP_24H = -2.5`, `TIER2_EXIT_DROP_24H = -2.0`, `TIER2_ADX_4H = 25.0`, `TIER2_EXIT_ADX_4H = 22.0`, `TIER3_DROP_24H = -4.5`, `TIER3_EXIT_DROP_24H = -3.8`, `TIER3_RSI_4H = 30.0`, `TIER3_EXIT_RSI_4H = 34.0`).
  * Implemented pure non-cached `compute_btc_tier(metrics, previous_tier)` evaluating Tier 3 first (`24h` drop from closed `1h` candles, `4h` RSI, or unavailable feed), then Tier 2, then explicit `BULLISH` (both `1h` and `4h` closed prices `>= EMA20`) vs `TIER1_MILD`.
  * Enforced 2-consecutive-closed-1h-bar exit requirement for `TIER3_CRASH` stepping down exclusively to `TIER2_SEVERE` first; added offline unit tests in `test_btc_tiers.py` covering `-2.5%` flicker hysteresis and Tier 3 recovery.
  * Labelled `ADX(1h)` and `ADX(4h)` timeframes explicitly in BTC status display; kept SL/targets unchanged across all tiers.

### 2. Tier-Gated UI Controls (`app.py`)
* **Files Changed:** `app.py`
* **Exact Behavior:**
  * `TIER1_MILD`: yellow warning with single override checkbox.
  * `TIER2_SEVERE`: red warning, dual confirmation checkboxes, text-only `"Suggested capital: 50% in Tier 2 Bearish"` notice (logged practice capital remains unchanged for comparability), and strict `bearish_smart_ok` filtering when overridden.
  * `TIER3_CRASH`: red lock banner with zero override controls.

### 3. `btc_tier` Trade Column, `scans` Sheet Tab & Audit Split (`paper_store.py`, `audit_view.py`, `app.py`)
* **Files Changed:** `paper_store.py`, `audit_view.py`, `app.py`
* **Exact Implementation:**
  * Added `btc_tier` to all trade rows across all sources (`auto`, `MOM`, `MOM2`, `shadow`, `CTRL`, `main`, `RS`, `TOP`).
  * Added Google Sheet tab `scans` (`scan_id`, `time`, `exchange`, `model_version`, `scan_source`, `btc_tier`, `btc_24h_change`, `btc_rsi_4h`, `btc_adx_4h`, `btc_ema_state_1h`, `btc_ema_state_4h`, `scanned_count`, `dead_count`, `new_listing_count`, `failed_count`, `actionable_count`) with cached `get_last_btc_tier()` for hysteresis state.
  * Added `BTC Tier` breakdown table in `audit_view.py` splitting `Actionable`, `Shadow`, and `CTRL` separately per tier.
## Round 4 — Google Sheets Persistent Storage & Scheduled Background Refresh

### 1. Google Sheets Backend (`paper_store.py`, `app.py`)
* **Files Changed:** `paper_store.py`, `app.py`
* **Exact Rules & Implementation:**
  * Replaced full-file rewrites with incremental `append_rows(..., value_input_option="RAW")` for new trades and row-level `batch_update` matched strictly by `id` during `refresh_open_trades` so concurrent app sessions and background jobs never overwrite each other.
  * Enforced `RAW` string writes and string reads across all 52 columns so prices and ISO timestamps remain exact strings; added automatic sheet row expansion (`add_rows`) and automatic header expansion (`_ensure_headers`).
  * Added a 45-second in-memory read cache (`READ_CACHE_TTL = 45.0`) invalidated immediately after every write, plus exponential backoff retries (`_gsheet_retry`) for Google API quota/transient errors (`429`, `500`, `502`, `503`).
  * Removed silent fallback to local CSV: added `get_storage_status()` displaying a permanent sidebar badge (`🟢 Storage: Google Sheets` or `🟡 Storage: temporary local file (data is lost on restart)`).
  * Supported one-time local CSV import (`import_local_csv_to_sheet()`) and non-overwriting `id`-deduplicated merge-restore (`preview_merge_restore` / `apply_merge_restore`).

### 2. Dependencies & Rollback Guide (`requirements.txt`, `requirements-actions.txt`)
* **Files Changed:** `requirements.txt`, `requirements-actions.txt`
* **Exact Versions Pinned (Python `3.14.11`):**
  * Added `gspread==6.2.1` and `google-auth==2.41.1` to `requirements.txt`.
  * Created minimal `requirements-actions.txt` (`pandas==3.1.2`, `numpy==2.5.5`, `requests==2.34.2`, `gspread==6.2.1`, `google-auth==2.41.1` — excluding `streamlit`) for fast headless GitHub Actions runs.

### 3. Automated 30-Minute Background Refresh (`.github/workflows/refresh_trades.yml`)
* **Files Added:** `.github/workflows/refresh_trades.yml`
* **Exact Configuration:**
  * Scheduled every 30 minutes (`cron: "*/30 * * * *"`) plus manual `workflow_dispatch`, using `pip` caching, concurrency group `refresh-open-trades` (`cancel-in-progress: false`), and `timeout-minutes: 10`.
  * Logs storage status, count of open trades checked/updated, and total execution runtime in seconds.

### 4. Phase 2 Design Documented (No Code Written Yet)
* **Status:** Documented hourly headless scan workflow design (`cron: "0 * * * *"`) and operational risks (exchange `429` rate limits, Google Sheets 60 writes/min quota requiring single-batch `append_rows`, row growth management above `15,000` rows, and `~35s–65s` uncached scan runtime). Awaiting user approval before implementation.
# CHANGELOG — Shariah Quant Terminal (`v3-20261219` / `eval_version: v3-be`)

## Round 3 Fixes & UI Streamlining

### 1. Mobile Compact View & Disclaimers (`mobile_view.py`, `app.py`)
* **Files Changed:** `mobile_view.py` (new module), `app.py`
* **Exact Rules & Text:**
  * Added a third view mode (`"📱 Mobile"`) in `app.py` without altering Pro Terminal scoring, filters, or audit logic.
  * Displayed the exact `simple_view.py` Urdu disclaimer at both the top and bottom of `mobile_view.py`:
    `سیکھنے اور پریکٹس کے لیے سادہ اسکرین۔ یہ سرمایہ کاری کا مشورہ نہیں اور کسی منافع کی ضمانت نہیں۔`
  * Verified zero occurrences of `"safe"` or profit-guarantee wording anywhere in `mobile_view.py`.
  * Included single-line compact rows with coloured tier/category discs (`🟢 Optimal`, `🔵 Strong`, `🟡 Watch`, `🟠 ⚡ Momentum`, `🟡 ⚡ Building Momentum`, `🟣 🧭 RS`, `🔴 🚀 Top Mover`), direct exchange links, practice trade buttons, and expandable `📋 Copy Signal` blocks.
  * Streamlined Pro Terminal navigation in `app.py` from 6 tabs into 3 consolidated tabs (`📡 Market Scanner`, `🧪 Practice & Signals`, `📊 Signal Tracker`).

### 2. Non-Overwriting Merge Restore with Column Validation (`paper_store.py`, `paper_ui.py`)
* **Files Changed:** `paper_store.py`, `paper_ui.py`
* **Exact Rules:**
  * Replaced blind CSV overwrite on restore with `preview_merge_restore(uploaded_df)` and `apply_merge_restore(uploaded_df)` inside `paper_store.py`.
  * Validates required columns (`{"id", "symbol", "exchange", "opened_at", "entry", "sl", "t1", "status"}`) before allowing merge.
  * Deduplicates and merges strictly by `id` against current `paper_trades.csv`, displaying exact preview counts (`current rows / uploaded rows / new rows added / duplicates skipped`) and requiring explicit checkbox confirmation (`pt_confirm_merge`) before writing.

### 3. Backup Reminder (`paper_ui.py`)
* **Files Changed:** `paper_ui.py`
* **Exact Text:** Added visible warning notice adjacent to `⬇ Backup CSV`:
  `last backup reminder: download a backup before every code change`

### 4. Persistent Storage & Scheduled Refresh Design (Design Proposal Only)
* **Status:** Documented design comparing Google Sheets (`gspread` + Service Account) vs hosted PostgreSQL (Supabase/Neon), credential placement in `st.secrets` and GitHub Actions Secrets, `paper_store.py` encapsulation, and a 30-minute GitHub Actions cron refresh workflow. Recommended Google Sheets; awaiting explicit user approval before writing any storage integration code.

---

## Round 2 Summary (`v3-20261219` / `eval_version: v3-be`)
* **1h Volume Recording (`engine.py`, `paper_store.py`):** Added `vol_ratio_1h` (last closed 1h volume / median of previous 24 closed 1h volumes) and `vol_pct_1h` (percentile share of previous 72 closed 1h volumes below last closed 1h volume) for logging across all sources without altering scoring, tiers, or filters.
* **Logging Caps, Cooldown & Parallel Refresh (`app.py`, `paper_store.py`, `audit_view.py`):** Capped actionable auto-logs at `10`, `shadow` (`score >= 2`, rejected) at `15`, and `CTRL` (random baseline) at `10` per scan; enforced 4-hour (`14400s`) cooldown per `(coin, source)` pair; parallelized `refresh_open_trades` (`ThreadPoolExecutor(max_workers=8)`) with per-`(symbol, exchange)` candle caching; excluded `shadow` and `CTRL` from `Overall Summary` headline metrics.
* **BTC Guard & Data Layer (`engine.py`, `relative_strength.py`):** Made `check_btc_guard` fail-closed (`btc_safe=False`) on unavailable feed with `@st.cache_data(ttl=60)`; added timeframe kline caching (`15m/30m: 300s`, `1h: 600s`, `4h: 1800s`, `1d: 21600s`), 2-retry exponential backoff, HTTP `429` handling, structured non-live reasons (`new listing`, `no feed`, `api error`, `rate limited`), and unified Wilder RSI(14) edge cases (`100.0` on zero loss, `50.0` on zero gain & loss).
* **Pinned Dependencies (`requirements.txt`):** Pinned `streamlit==1.68.0`, `pandas==3.1.2`, `numpy==2.5.5`, `requests==2.34.2` from Streamlit Cloud Python `3.14.11` logs.

---

## Round 1 Summary (`v3-20261219` / `eval_version: v3-be`)
* **Versions & Columns:** `MODEL_VERSION = "v3-20261219"`, `EVAL_VERSION = "v3-be"`, added `eval_version`, `scan_id`, `passed_filters`, `filter_reason`, `flags`, `rsi_15m`, `adx_1h`, `atr1h_pct`, plus `model_version` filter in `audit_view.py`.
* **Momentum Split:** Preserved `MOM` (`1.5%` max SL, `1.0%` net target), added `MOM2` (`1.0%` max SL, `1.2%` net target), and labelled `RSI >= 58` candidates `MOM-F` (`not a confirmed signal`).
* **Halal List, Security & Copy:** Restored original 218-ticker `HALAL_COINS_LIST`; moved authentication to `st.secrets` (`APP_USER`, `APP_PASS`) with `hmac.compare_digest` and 5-minute lockout after 5 wrong tries; updated `simple_view.py` disclaimers and `top_movers.py` Urdu labels.
* **Break-Even & Charts:** Implemented `BE` status with `0.05%` slippage and same-candle check on `T1` touch; added `#2e7d32`/`#c62828`/`#9e9e9e` chart colours and dual win rates (`TP vs SL` and `Incl. Exp/BE`).
