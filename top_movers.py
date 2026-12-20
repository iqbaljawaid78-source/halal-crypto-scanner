import streamlit as st
import pandas as pd
import requests
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import movers_enrich
import paper_store as ps
from engine import get_klines, calc_indicators_closed, MODEL_VERSION
from market_health import dead_reason, normalize_1h
from helpers import safe_sl

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept": "application/json"
}

PKT = timezone(timedelta(hours=5))

def format_mover_price(price):
    try:
        p = float(price)
        if p == 0:
            return "0.00"
        if p >= 1000:
            return f"{p:,.2f}"
        elif p >= 1:
            return f"{p:,.4f}"
        elif p >= 0.01:
            return f"{p:,.5f}"
        else:
            return f"{p:,.8f}".rstrip('0').rstrip('.')
    except Exception:
        return str(price)

@st.cache_data(ttl=60)
def fetch_24h_tickers(exchange_name):
    tickers = {}
    errors = []
    fetched_pkt = datetime.now(PKT).strftime("%d %b %Y, %I:%M:%S %p")

    if exchange_name == "Binance":
        b_urls = [
            "https://data-api." + "binance" + ".vision/api/v3/ticker/24hr",
            "https://api1." + "binance" + ".com/api/v3/ticker/24hr",
            "https://api." + "binance" + ".com/api/v3/ticker/24hr"
        ]
        for url in b_urls:
            try:
                resp = requests.get(url, headers=HEADERS, timeout=10)
                if resp.status_code == 200:
                    data = resp.json()
                    if isinstance(data, list) and len(data) > 0:
                        for item in data:
                            sym = item.get("symbol", "")
                            if sym.endswith("USDT"):
                                coin = sym[:-4]
                                tickers[coin] = {
                                    "price": float(item.get("lastPrice", 0) or 0),
                                    "chg24": float(item.get("priceChangePercent", 0) or 0),
                                    "vol_usdt": float(item.get("quoteVolume", 0) or 0),
                                    "high24": float(item.get("highPrice", 0) or 0),
                                    "low24": float(item.get("lowPrice", 0) or 0),
                                }
                        break
                else:
                    errors.append(f"HTTP {resp.status_code}")
            except Exception as e:
                errors.append(str(e))

    elif exchange_name == "KuCoin":
        url = "https://api." + "kucoin" + ".com/api/v1/market/allTickers"
        try:
            resp = requests.get(url, headers=HEADERS, timeout=12)
            if resp.status_code == 200:
                data = resp.json().get("data", {}).get("ticker", [])
                for item in data:
                    sym = item.get("symbol", "")
                    if sym.endswith("-USDT"):
                        coin = sym[:-5]
                        tickers[coin] = {
                            "price": float(item.get("last", 0) or 0),
                            "chg24": float(item.get("changeRate", 0) or 0) * 100,
                            "vol_usdt": float(item.get("volValue", 0) or 0),
                            "high24": float(item.get("high", 0) or 0),
                            "low24": float(item.get("low", 0) or 0),
                        }
            else:
                errors.append(f"HTTP {resp.status_code}")
        except Exception as e:
            errors.append(str(e))

    elif exchange_name == "MEXC":
        url = "https://api." + "mexc" + ".com/api/v3/ticker/24hr"
        try:
            resp = requests.get(url, headers=HEADERS, timeout=12)
            if resp.status_code == 200:
                data = resp.json()
                for item in data:
                    sym = item.get("symbol", "")
                    if sym.endswith("USDT"):
                        coin = sym[:-4]
                        pct = float(item.get("priceChangePercent", 0) or 0)
                        if abs(pct) < 1:
                            pct = pct * 100
                        tickers[coin] = {
                            "price": float(item.get("lastPrice", 0) or 0),
                            "chg24": pct,
                            "vol_usdt": float(item.get("quoteVolume", 0) or 0),
                            "high24": float(item.get("highPrice", 0) or 0),
                            "low24": float(item.get("lowPrice", 0) or 0),
                        }
            else:
                errors.append(f"HTTP {resp.status_code}")
        except Exception as e:
            errors.append(str(e))

    return tickers, errors, fetched_pkt

@st.cache_data(ttl=120)
def fetch_1h_health_and_rsi(symbol, exchange_name):
    df1h = get_klines(symbol, "1h", exchange_name, 75)
    if df1h is None or len(df1h) < 35:
        return "inactive (no 1h feed)", None, None, None
    h1_closed = normalize_1h(df1h.iloc[:-1])
    d_reason = dead_reason(h1_closed)
    if d_reason and d_reason != "new listing":
        return d_reason, None, None, None
    _, _, _, rsi1h, atr1h, adx1h = calc_indicators_closed(df1h)
    return None, round(float(rsi1h), 1), float(atr1h), round(float(adx1h), 1)
def _build_top_trade_sig(row, exchange_name, fee_pct, t1_net, t2_net, btc_bearish):
    entry = float(row["price"])
    atr1h = row.get("atr1h") or (entry * 0.015)
    atr1h_pct = round((atr1h / entry) * 100, 3) if entry > 0 else 0.0
    raw_sl = entry - (atr1h * 1.5)
    sl, _ = safe_sl(entry, raw_sl)
    fee_dec = fee_pct / 100.0
    t1 = entry * (1 + t1_net + fee_dec)
    t2 = entry * (1 + t2_net + fee_dec)
    est_h = round((t2 - entry) / atr1h, 1) if atr1h > 0 else 4.0
    return {
        "symbol": row["symbol"],
        "exchange": exchange_name,
        "entry": entry,
        "sl": sl,
        "t1": t1,
        "t2": t2,
        "est_hours": est_h,
        "est_hours_alt": est_h,
        "score_n": row.get("score_n", 0),
        "score_pts": row.get("score_pts", "TOP"),
        "tier": row.get("tier", "TOP"),
        "btc_state": "BEARISH" if btc_bearish else "BULLISH",
        "vol_ratio": "",
        "flags": str(row.get("flags", "")).replace(" ", ";"),
        "rsi_15m": "",
        "adx_1h": row.get("adx_1h", ""),
        "atr1h_pct": atr1h_pct,
        "model_version": MODEL_VERSION,
    }

def _render_mover_table_and_actions(df_sub, tab_key, exchange_name, capital, fee_pct, t1_net, t2_net, btc_bearish, allow_risky):
    disp = pd.DataFrame()
    disp["Coin"] = df_sub["symbol"]
    disp["Price"] = df_sub["price"].apply(format_mover_price)
    disp["24h Change"] = df_sub["chg24"].apply(lambda x: f"🟢 +{x:.2f}%" if x > 0 else f"🔴 {x:.2f}%")
    disp["vs BTC"] = df_sub["vs_btc"].apply(lambda x: f"{x:+.2f}%")
    disp["from 24h high %"] = df_sub["from_high"].apply(lambda x: f"{x:.2f}%" if pd.notnull(x) else "—")
    disp["from 24h low %"] = df_sub["from_low"].apply(lambda x: f"+{x:.2f}%" if pd.notnull(x) else "—")
    disp["RSI(1h)"] = df_sub["rsi_1h"].apply(lambda x: f"{x:.1f}" if pd.notnull(x) else "—")
    disp["flags"] = df_sub["flags"].replace("", "—")
    disp["Main Score"] = df_sub["main_score"]
    disp["Volume ($)"] = df_sub["vol_usdt"].apply(lambda x: f"${x:,.0f}")

    st.dataframe(disp, use_container_width=True, hide_index=True)

    st.markdown("##### 🎯 پریکٹس ٹریڈ شروع کریں")
    for idx, r in df_sub.iterrows():
        raw_flags = str(r.get("flags", ""))
        is_risky = any(f in raw_flags for f in ("thin", "spike-fade", "extended"))
        blocked = is_risky and (not allow_risky)

        sig = _build_top_trade_sig(r, exchange_name, fee_pct, t1_net, t2_net, btc_bearish)
        levels_txt = (
            f"Buy `{format_mover_price(sig['entry'])}` | "
            f"SL `{format_mover_price(sig['sl'])}` | "
            f"T1 `{format_mover_price(sig['t1'])}` | "
            f"T2 `{format_mover_price(sig['t2'])}`"
        )

        c1, c2, c3 = st.columns([3.0, 2.5, 1.5])
        c1.markdown(f"**{r['symbol']}** · `{r['chg24']:+.2f}%` · اسکور: {r['main_score']}  \n{levels_txt}")
        c2.caption(f"نشان: `{raw_flags if raw_flags else 'کوئی نہیں'}` | RSI(1h): `{r['rsi_1h'] if pd.notnull(r['rsi_1h']) else '—'}`")
        if c3.button("▶ Start practice trade", key=f"top_pt_{tab_key}_{r['symbol']}", disabled=blocked, use_container_width=True):
            ok, msg = ps.add_trade(sig, capital, fee_pct, override_used=btc_bearish, source="TOP")
            (st.success if ok else st.warning)(msg)

def render_top_movers_tab(halal_coins, exchange_name="Binance", btc_bearish=False, last_signals=None, capital=100.0, fee_pct=0.20, t1_net=0.014, t2_net=0.02):
    st.subheader(f"🚀 Top Movers — {exchange_name}")

    if btc_bearish:
        st.warning("⚠️ مارکیٹ کمزور ہے، اس لیے بریک آؤٹ ناکام ہونے کا خطرہ زیادہ ہے۔")

    c_btn, c_vol, c_time = st.columns([1.2, 2.5, 2.3])
    with c_btn:
        if st.button("🔄 ریفریش ڈیٹا", key="refresh_movers", use_container_width=True):
            fetch_24h_tickers.clear()
            fetch_1h_health_and_rsi.clear()
    with c_vol:
        min_vol = st.slider("minimum 24h volume (USDT)", min_value=0, max_value=10_000_000, value=1_000_000, step=100_000, key="tm_min_vol")

    with st.spinner(f"{exchange_name} سے لائیو ڈیٹا حاصل کیا جا رہا ہے..."):
        all_tickers, errors, fetched_pkt = fetch_24h_tickers(exchange_name)

    with c_time:
        st.caption(f"🕒 آخری ریفریش (پاکستان وقت): **{fetched_pkt}**")

    if not all_tickers:
        st.warning("اس وقت ایکسچینج سے ڈیٹا موصول نہیں ہو سکا۔ ریفریش بٹن دبائیں۔")
        if errors:
            st.caption(f"تکنیکی تفصیل: {errors[0]}")
        return

    btc_chg24 = float(all_tickers.get("BTC", {}).get("chg24", 0.0))
    sig_map = {s["symbol"]: s for s in (last_signals or []) if s.get("symbol")}
    clean_watchlist = set(c.strip().upper().replace("USDT", "").replace("/USDT", "") for c in halal_coins if c.strip())

    my_raw = []
    outside_raw = []

    for sym, d in all_tickers.items():
        if d["price"] <= 0 or d["vol_usdt"] < min_vol:
            continue
        item = {
            "symbol": sym,
            "price": d["price"],
            "chg24": d["chg24"],
            "vol_usdt": d["vol_usdt"],
            "high24": d["high24"],
            "low24": d["low24"],
        }
        if sym in clean_watchlist:
            my_raw.append(item)
        else:
            outside_raw.append(item)

    if not my_raw:
        st.warning(f"آپ کی فہرست کا کوئی کوائن ${min_vol:,.0f} کم از کم والیوم کی شرط پر پورا نہیں اترا۔")
    else:
        enriched_my = movers_enrich.enrich(my_raw, btc_chg24, min_vol=min_vol)

        by_gain = sorted(enriched_my, key=lambda x: x["chg24"], reverse=True)[:15]
        by_vol = sorted(enriched_my, key=lambda x: x["vol_usdt"], reverse=True)[:15]
        cand_syms = list({r["symbol"] for r in (by_gain + by_vol)})

        health_map = {}
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = {ex.submit(fetch_1h_health_and_rsi, s, exchange_name): s for s in cand_syms}
            for f in as_completed(futs):
                s = futs[f]
                try:
                    health_map[s] = f.result()
                except Exception:
                    health_map[s] = (None, None, None, None)

        final_rows = []
        for r in enriched_my:
            sym = r["symbol"]
            d_reason, rsi_1h, atr_1h, adx_1h = health_map.get(sym, (None, None, None, None))
            if d_reason:
                continue
            r["rsi_1h"] = rsi_1h
            r["atr1h"] = atr_1h
            r["adx_1h"] = adx_1h
            if rsi_1h is not None and rsi_1h > 70:
                r["flags"] = (r["flags"] + " hot").strip()

            msig = sig_map.get(sym)
            if msig:
                r["main_score"] = f"{msig['score_n']}/5 ({msig['score_pts']})"
                r["score_n"] = msig["score_n"]
                r["score_pts"] = msig["score_pts"]
                r["tier"] = msig.get("tier", f"{msig['score_n']}/5")
            else:
                r["main_score"] = "—"
                r["score_n"] = 0
                r["score_pts"] = "TOP"
                r["tier"] = "TOP"
            final_rows.append(r)

        if final_rows:
            df_my = pd.DataFrame(final_rows)
            allow_risky = st.checkbox(
                "⚠️ خطرے کے نشان والے کوائنز پر پریکٹس ٹریڈ کی اجازت دیں",
                value=False,
                key="tm_allow_risky"
            )

            tab_gainers, tab_volume = st.tabs(["ٹاپ گینرز", "زیادہ والیم"])

            with tab_gainers:
                gainers_df = df_my.sort_values(by="chg24", ascending=False).head(15).reset_index(drop=True)
                _render_mover_table_and_actions(gainers_df, "gain", exchange_name, capital, fee_pct, t1_net, t2_net, btc_bearish, allow_risky)

            with tab_volume:
                vol_df = df_my.sort_values(by="vol_usdt", ascending=False).head(15).reset_index(drop=True)
                _render_mover_table_and_actions(vol_df, "vol", exchange_name, capital, fee_pct, t1_net, t2_net, btc_bearish, allow_risky)

    st.divider()
    with st.expander(f"Outside my list (not screened) — ({len(outside_raw)} pairs)"):
        st.warning("not screened, check before trading")
        if outside_raw:
            out_enriched = movers_enrich.enrich(outside_raw, btc_chg24, min_vol=min_vol)
            out_df = pd.DataFrame(out_enriched).sort_values(by="chg24", ascending=False).head(30)
            o_disp = pd.DataFrame()
            o_disp["Coin"] = out_df["symbol"]
            o_disp["Status"] = "not screened, check before trading"
            o_disp["Price"] = out_df["price"].apply(format_mover_price)
            o_disp["24h Change"] = out_df["chg24"].apply(lambda x: f"{x:+.2f}%")
            o_disp["vs BTC"] = out_df["vs_btc"].apply(lambda x: f"{x:+.2f}%")
            o_disp["from 24h high %"] = out_df["from_high"].apply(lambda x: f"{x:.2f}%" if pd.notnull(x) else "—")
            o_disp["from 24h low %"] = out_df["from_low"].apply(lambda x: f"+{x:.2f}%" if pd.notnull(x) else "—")
            o_disp["flags"] = out_df["flags"].replace("", "—")
            o_disp["Volume ($)"] = out_df["vol_usdt"].apply(lambda x: f"${x:,.0f}")
            st.dataframe(o_disp, use_container_width=True, hide_index=True)
        else:
            st.info("اس والیوم فلٹر پر فہرست سے باہر کوئی پیئر نہیں ملا۔")
