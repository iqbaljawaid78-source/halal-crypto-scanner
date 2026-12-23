import streamlit as st
import requests
from datetime import datetime, timezone
from helpers import fmt_price
from cache_shim import cache_data
from top_movers import fetch_24h_tickers, fetch_1h_health_and_rsi, _build_top_trade_sig
from feed_builder import CATEGORY_LABELS, FEED_RANK_CONFIG, get_category_order
import paper_store as ps

_mob_sess = requests.Session()
_mob_sess.headers.update({"User-Agent": "Mozilla/5.0"})

@cache_data(ttl=25)
def _fetch_live_spot_prices(exchange_name, symbols_tuple):
    syms = {str(s).strip().upper() for s in symbols_tuple if str(s).strip()}
    if not syms:
        return {}
    tickers = fetch_24h_tickers(exchange_name)
    out = {}
    for s in syms:
        if s in tickers and float(tickers[s].get("price", 0)) > 0:
            out[s] = float(tickers[s]["price"])
    return out

def _scan_age_minutes(scan_time_str):
    try:
        dt = datetime.fromisoformat(str(scan_time_str).strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 60.0)
    except Exception:
        return None

def _format_evidence_badge(stats_df, cat_key, btc_tier):
    min_n = int(FEED_RANK_CONFIG["MIN_SAMPLE_N"])
    if stats_df is None or stats_df.empty:
        return f"N=0 | evidence insufficient ({min_n} blocks missing)"
    sub = stats_df[
        (stats_df["category"].astype(str) == cat_key)
        & (stats_df["btc_tier_group"].astype(str).str.upper() == str(btc_tier).upper())
    ]
    if sub.empty:
        return f"N=0 | evidence insufficient ({min_n} blocks missing)"
    row = sub.iloc[0]
    try:
        n_b = int(float(str(row.get("n_blocks", 0))))
    except Exception:
        n_b = 0
    if n_b < min_n:
        miss = max(0, min_n - n_b)
        return f"N={n_b} | evidence insufficient ({miss} blocks missing)"
    try:
        ex_val = float(str(row.get("excess_r", "")).split()[0])
        ci_hi = float(str(row.get("ci_upper", "")))
        margin = abs(ci_hi - ex_val)
        return f"N={n_b} | {ex_val:+.2f}R (±{margin:.2f}) vs CTRL"
    except Exception:
        return f"N={n_b} | evidence insufficient"

def _render_filtered_candidates_feed(exchange_name, override_btc):
    st.markdown("### 🎯 آج کے امیدوار (فلٹر کے مطابق)")
    st.caption("order is by filter, not proven")

    feed_df = ps.load_latest_feed()
    stats_df = ps.load_category_stats()

    if feed_df is None or feed_df.empty:
        st.info("اس وقت کوئی سیٹ اپ فلٹر پاس نہیں کرتا۔ انتظار بھی ایک فیصلہ ہے۔")
        st.caption("12 comparisons (4 categories x 3 tiers); a single positive result can be luck, so two consecutive weeks are required")
        return

    feed_tier = str(feed_df["btc_tier"].iloc[0]).strip().upper()
    scan_time_str = str(feed_df["scan_time"].iloc[0]).strip()
    age_mins = _scan_age_minutes(scan_time_str)
    stale_limit = int(FEED_RANK_CONFIG["STALE_MINUTES"])
    is_stale = (age_mins is not None and age_mins > stale_limit)

    if age_mins is not None:
        if is_stale:
            st.error(f"⏳ stale — scan {int(age_mins)} minutes ago (>{stale_limit}m old; waiting for next hourly scan)")
        else:
            st.caption(f"🕒 scan {int(age_mins)} minutes ago · Tier: `{feed_tier}`")

    if feed_tier == "TIER3_CRASH":
        st.error("🔴 TIER 3 CRASH: اس وقت کوئی سیٹ اپ فلٹر پاس نہیں کرتا۔ انتظار بھی ایک فیصلہ ہے۔")
        return

    tier2_locked = (feed_tier == "TIER2_SEVERE" and not override_btc)
    if tier2_locked:
        st.warning("🟠 TIER 2 SEVERE BEARISH: انٹری قیمتیں دیکھنے کے لیے اوپر دونوں تصدیقی چیک باکس آن کریں۔")

    cat_order = get_category_order(feed_tier)
    available_cats = [c for c in cat_order if not feed_df[feed_df["category"] == c].empty]
    if not available_cats:
        st.info("اس وقت کوئی سیٹ اپ فلٹر پاس نہیں کرتا۔ انتظار بھی ایک فیصلہ ہے۔")
        st.caption("12 comparisons (4 categories x 3 tiers); a single positive result can be luck, so two consecutive weeks are required")
        return

    top_cat = available_cats[0]
    top_cat_rows = feed_df[feed_df["category"] == top_cat].head(int(FEED_RANK_CONFIG["TOP_COINS_MAX"]))
    displayed_syms = tuple(top_cat_rows["coin"].astype(str).str.upper().tolist())
    live_prices = _fetch_live_spot_prices(exchange_name, displayed_syms)
    drift_limit = float(FEED_RANK_CONFIG["DRIFT_MAX_PCT"])

    for idx_cat, cat_key in enumerate(available_cats):
        cat_rows = feed_df[feed_df["category"] == cat_key].head(int(FEED_RANK_CONFIG["TOP_COINS_MAX"]))
        badge = _format_evidence_badge(stats_df, cat_key, feed_tier)
        cat_title = CATEGORY_LABELS.get(cat_key, cat_key)

        if idx_cat == 0:
            st.markdown(f"**#1 {cat_title}** · `{badge}`")
            container_ctx = st.container(border=True)
        else:
            container_ctx = st.expander(f"#{idx_cat + 1} {cat_title} ({len(cat_rows)}) · {badge}", expanded=False)

        with container_ctx:
            for _, r in cat_rows.iterrows():
                coin = str(r.get("coin", "")).strip().upper()
                rank_n = str(r.get("rank", ""))
                scan_entry = float(r.get("entry") or 0.0)
                cur_p = live_prices.get(coin)
                drift_pct = (abs(cur_p - scan_entry) / scan_entry * 100.0) if (cur_p and scan_entry > 0) else 0.0
                setup_changed = (drift_pct > drift_limit)

                st.markdown(f"**#{rank_n} {coin}**")
                if is_stale:
                    st.caption("⚠️ stale — پرانا اسکین، نئے گھنٹے کے اسکین کا انتظار کریں۔")
                elif tier2_locked:
                    st.caption("🔒 Tier 2 Bearish — دونوں تصدیقوں کے بعد انٹری نظر آئے گی۔")
                elif setup_changed:
                    st.caption(f"⚠️ setup changed — قیمت اسکین وقت سے {drift_pct:.2f}% ہٹ چکی ہے (انٹری چھپا دی گئی)۔")
                else:
                    st.caption(
                        f"Buy: `{fmt_price(r.get('entry'))}` · SL: `{fmt_price(r.get('sl'))}` · "
                        f"T1: `{fmt_price(r.get('t1'))}` · T2: `{fmt_price(r.get('t2'))}`"
                    )

    st.caption("12 comparisons (4 categories x 3 tiers); a single positive result can be luck, so two consecutive weeks are required")
def _build_mobile_copy_text(r):
    return (
        f"SHARIAH SPOT SETUP | {r['symbol']}\n"
        f"Score: {r['score']}/5 ({r['score_pts']}) | {r['cap']}\n"
        f"Buy Entry: {fmt_price(r['entry'])}\n"
        f"Stop-Loss (SL): {fmt_price(r['sl'])} (-{r['sl_pct']:.2f}%)\n"
        f"Target 1 (T1): {fmt_price(r['tp1'])} (net +{r['tp1_net']:.2f}%)\n"
        f"Target 2 (T2): {fmt_price(r['tp2'])} (net +{r['tp2_net']:.2f}%)\n"
        f"Est. Time: ~{r['est_h']}h"
    )

def _render_setup_metrics(entry_p, sl_p, sl_pct, t1_p, t1_net_pct, t2_p, t2_net_pct):
    c1, c2 = st.columns(2)
    c1.metric("Buy Entry", fmt_price(entry_p))
    c2.metric("Stop-Loss (SL)", fmt_price(sl_p), f"-{sl_pct:.2f}%", delta_color="inverse")
    c3, c4 = st.columns(2)
    c3.metric("Target 1 (T1)", fmt_price(t1_p), f"net +{t1_net_pct:.2f}%")
    c4.metric("Target 2 (T2)", fmt_price(t2_p), f"net +{t2_net_pct:.2f}%")

def render_mobile_mode(
    live_results,
    rs_results,
    watchlist_coins,
    exchange_name="Binance",
    btc_bullish=True,
    btc_status="",
    capital=100.0,
    fee_pct=0.2,
    t1_net=0.014,
    t2_net=0.02,
    override_btc=False,
):
    st.warning("⚠️ **اہم انتباہ:** کرپٹو ٹریڈنگ میں شدید مالی نقصان کا خطرہ ہے۔ یہ ایپ صرف تعلیمی اور پریکٹس مقاصد کے لیے ہے۔ کوئی بھی فیصلہ اپنی ذمہ داری پر کریں۔")

    if btc_bullish:
        st.success(f"🟢 {btc_status}")
    else:
        st.error(f"🔴 {btc_status}")

    _render_filtered_candidates_feed(exchange_name, override_btc)
    st.divider()

    m_tab1, m_tab2, m_tab3, m_tab4 = st.tabs([
        "🎯 Signals", "🚀 Movers", "🧭 RS", "🧪 Practice"
    ])

    with m_tab1:
        if not live_results:
            st.info("لائیو واچ لسٹ اسکین کے لیے اوپر **Scan** بٹن دبائیں۔")
        else:
            sig_filter = st.radio(
                "فلٹر منتخب کریں:",
                ["سب (All)", "⚡ Momentum", "📋 Watchlist (4/5–5/5)"],
                horizontal=True,
                key="mob_sig_filter",
            )
            allow_show = btc_bullish or override_btc
            base_pool = [r for r in live_results if allow_show or r.get("bearish_smart_ok")]

            if sig_filter == "⚡ Momentum":
                top_sigs = [r for r in base_pool if r.get("is_momentum")]
            elif sig_filter == "📋 Watchlist (4/5–5/5)":
                top_sigs = [r for r in base_pool if r.get("actionable") and not r.get("is_momentum")]
            else:
                top_sigs = [r for r in base_pool if r.get("actionable") or r.get("is_momentum")]

            if not top_sigs:
                st.info("اس فلٹر میں اس وقت کوئی سیٹ اپ موجود نہیں۔ انتظار بھی ایک فیصلہ ہے۔")
            for idx, r in enumerate(top_sigs[:12]):
                kind_badge = "⚡ Momentum" if r.get("is_momentum") else f"{r.get('score', 0)}/5"
                with st.container(border=True):
                    st.markdown(f"**{kind_badge} · {r['display']}** · `{r['cap']}`")
                    if allow_show:
                        _render_setup_metrics(
                            r["entry"], r["sl"], r["sl_pct"],
                            r["tp1"], r["tp1_net"], r["tp2"], r["tp2_net"]
                        )
                        with st.expander("📋 Copy Signal"):
                            st.code(_build_mobile_copy_text(r), language=None)
                        if st.button("▶ Start Practice Trade", key=f"mob_pt_{r['symbol']}_{idx}", use_container_width=True):
                            sig_p = dict(r)
                            sig_p["score_n"] = r["score"]
                            sig_p["t1"] = r["tp1"]
                            sig_p["t2"] = r["tp2"]
                            src_p = "MOM" if r.get("is_momentum") else "main"
                            ok, msg = ps.add_trade(sig_p, capital, fee_pct, override_used=(not btc_bullish and override_btc), source=src_p)
                            (st.success if ok else st.warning)(msg)
                    else:
                        st.caption("🔒 انٹری قیمتیں دیکھنے کے لیے اوپر Override چیک باکس آن کریں۔")
    with m_tab2:
        tickers = fetch_24h_tickers(exchange_name)
        if not tickers:
            st.info("ٹاپ موورز ڈیٹا فی الحال دستیاب نہیں۔")
        else:
            sig_map = {str(s.get("symbol", "")).upper(): s for s in (live_results or [])}
            gainers = []
            for c in watchlist_coins:
                sym = str(c).strip().upper()
                t = tickers.get(sym)
                if t and float(t.get("pct_24h", 0)) > 0:
                    s_base = sig_map.get(sym, {})
                    merged = dict(s_base)
                    merged.update({
                        "symbol": sym,
                        "price": t["price"],
                        "pct_24h": t["pct_24h"],
                        "q_vol": t["q_vol"],
                    })
                    gainers.append(merged)
            gainers.sort(key=lambda x: x["pct_24h"], reverse=True)
            allow_tm = btc_bullish or override_btc

            for idx, g in enumerate(gainers[:10]):
                sig_tm = _build_top_trade_sig(
                    g, exchange_name, (not btc_bullish), fee_pct, t1_net, t2_net,
                    btc_tier="BULLISH" if btc_bullish else "TIER1_MILD"
                )
                ep = float(sig_tm["entry"])
                sl_pct_tm = ((ep - float(sig_tm["sl"])) / ep * 100.0) if ep > 0 else 1.5
                t1_net_tm = (((float(sig_tm["t1"]) - ep) / ep * 100.0) - fee_pct) if ep > 0 else (t1_net * 100.0)
                t2_net_tm = (((float(sig_tm["t2"]) - ep) / ep * 100.0) - fee_pct) if ep > 0 else (t2_net * 100.0)

                with st.container(border=True):
                    st.markdown(f"**🚀 {g['symbol']}** · `{g['pct_24h']:+.2f}%` · Score `{sig_tm['tier']}`")
                    if allow_tm:
                        _render_setup_metrics(ep, sig_tm["sl"], sl_pct_tm, sig_tm["t1"], t1_net_tm, sig_tm["t2"], t2_net_tm)
                        if st.button("▶ Practice (TOP)", key=f"mob_tm_{g['symbol']}_{idx}", use_container_width=True):
                            ok, msg = ps.add_trade(sig_tm, capital, fee_pct, override_used=(not btc_bullish), source="TOP")
                            (st.success if ok else st.warning)(msg)
                    else:
                        st.caption("🔒 انٹری قیمتیں دیکھنے کے لیے اوپر Override چیک باکس آن کریں۔")

    with m_tab3:
        if not rs_results:
            st.info("RS نتائج اور مکمل قیمتیں دیکھنے کے لیے اوپر **Scan** دبائیں۔")
        else:
            sig_map_rs = {str(s.get("symbol", "")).upper(): s for s in (live_results or [])}
            allow_rs = btc_bullish or override_btc
            for idx, item in enumerate(rs_results[:10]):
                sym = str(item.get("symbol", "")).strip().upper()
                rs_ex = float(item.get("rs_excess_pct", 0))
                s_full = sig_map_rs.get(sym)
                with st.container(border=True):
                    st.markdown(f"**🧭 {sym}** · RS vs BTC: `{rs_ex:+.2f}%`")
                    if s_full and allow_rs:
                        _render_setup_metrics(
                            s_full["entry"], s_full["sl"], s_full["sl_pct"],
                            s_full["tp1"], s_full["tp1_net"], s_full["tp2"], s_full["tp2_net"]
                        )
                        if st.button("▶ Practice (RS)", key=f"mob_rs_{sym}_{idx}", use_container_width=True):
                            sig_rs = dict(s_full)
                            sig_rs["score_n"] = s_full["score"]
                            sig_rs["t1"] = s_full["tp1"]
                            sig_rs["t2"] = s_full["tp2"]
                            ok, msg = ps.add_trade(sig_rs, capital, fee_pct, override_used=(not btc_bullish), source="RS")
                            (st.success if ok else st.warning)(msg)
                    elif not allow_rs:
                        st.caption("🔒 انٹری قیمتیں دیکھنے کے لیے اوپر Override چیک باکس آن کریں۔")
                    else:
                        st.caption("مکمل انٹری اور ٹارگٹ کے لیے اوپر **Scan** دبائیں۔")

    with m_tab4:
        if st.button("🔄 Refresh Open Trades", key="mob_ref_btn", use_container_width=True):
            n_u, errs = ps.refresh_open_trades()
            st.success(f"Updated {n_u} open trades.")
            for e in errs:
                st.warning(e)
        df_p = ps.load()
        open_p = df_p[df_p["status"] == "OPEN"] if not df_p.empty else df_p
        if open_p is not None and not open_p.empty:
            st.dataframe(open_p[["symbol", "source", "btc_tier", "entry", "t1_status", "t2_status"]], use_container_width=True, hide_index=True)
        else:
            st.info("ابھی کوئی کھلی پریکٹس ٹریڈ موجود نہیں۔")

    st.divider()
    st.caption("⚠️ **دستبرداری:** کرپٹو مارکیٹ انتہائی غیر مستحکم ہے۔ تمام تجزیے اور پریکٹس ریکارڈز صرف تعلیمی رہنمائی کے لیے ہیں—کسی منافع کی ضمانت نہیں دی جاتی۔")
