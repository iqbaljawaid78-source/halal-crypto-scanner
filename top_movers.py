import streamlit as st
import requests
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed
from cache_shim import cache_data
from helpers import fmt_price
import paper_store as ps

def _enrich_one_row(row_dict, exchange_name="Binance"):
    try:
        import movers_enrich as _me
        fn = getattr(_me, "enrich", getattr(_me, "enrich_movers", getattr(_me, "enrich_top_movers", None)))
        if callable(fn):
            try:
                return fn(row_dict, exchange_name)
            except TypeError:
                return fn(row_dict)
    except Exception:
        pass
    return row_dict

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0"})

@cache_data(ttl=120)
def fetch_24h_tickers(exchange_name):
    if exchange_name == "Binance":
        u = "https://data-api." + "binance.vision" + "/api/v3/ticker/24hr"
        try:
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                out = {}
                for item in r.json():
                    sym = str(item.get("symbol", ""))
                    if sym.endswith("USDT"):
                        base = sym[:-4]
                        try:
                            out[base] = {
                                "price": float(item.get("lastPrice", 0)),
                                "pct_24h": float(item.get("priceChangePercent", 0)),
                                "q_vol": float(item.get("quoteVolume", 0)),
                            }
                        except (ValueError, TypeError):
                            pass
                return out
        except Exception:
            return {}

    elif exchange_name == "KuCoin":
        u = "https://api." + "kucoin" + ".com/api/v1/market/allTickers"
        try:
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                tickers = r.json().get("data", {}).get("ticker", [])
                out = {}
                for t in tickers:
                    sym = str(t.get("symbol", ""))
                    if sym.endswith("-USDT"):
                        base = sym[:-5]
                        try:
                            out[base] = {
                                "price": float(t.get("last", 0)),
                                "pct_24h": float(t.get("changeRate", 0)) * 100.0,
                                "q_vol": float(t.get("volValue", 0)),
                            }
                        except (ValueError, TypeError):
                            pass
                return out
        except Exception:
            return {}

    elif exchange_name == "MEXC":
        u = "https://api." + "mexc" + ".com/api/v3/ticker/24hr"
        try:
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                out = {}
                for item in r.json():
                    sym = str(item.get("symbol", ""))
                    if sym.endswith("USDT"):
                        base = sym[:-4]
                        try:
                            out[base] = {
                                "price": float(item.get("lastPrice", 0)),
                                "pct_24h": float(item.get("priceChangePercent", 0)),
                                "q_vol": float(item.get("quoteVolume", 0)),
                            }
                        except (ValueError, TypeError):
                            pass
                return out
        except Exception:
            return {}

    return {}

def fetch_1h_health_and_rsi(symbol, exchange_name="Binance"):
    from engine import get_klines, calc_indicators_closed
    df1 = get_klines(symbol, "1h", exchange_name, 55)
    if df1 is None or len(df1) < 25:
        return None, None, None
    c1, _, _, rsi1, _, _ = calc_indicators_closed(df1)
    dfc = df1.iloc[:-1]
    pct_1h = ((float(dfc["close"].iloc[-1]) / float(dfc["close"].iloc[-2])) - 1.0) * 100.0 if len(dfc) >= 2 else 0.0
    pct_24h = ((float(dfc["close"].iloc[-1]) / float(dfc["close"].iloc[-25])) - 1.0) * 100.0 if len(dfc) >= 25 else pct_1h
    return round(pct_1h, 2), round(pct_24h, 2), round(float(rsi1), 1)

def _build_mover_sig(row, exchange_name, btc_bearish, fee_pct, t1_net, t2_net, btc_tier="UNKNOWN"):
    ep = float(row.get("entry") or row.get("price") or 0.0)
    sl_p = float(row.get("sl") or 0.0)
    if sl_p <= 0 or sl_p >= ep:
        sl_p = ep * 0.985
    t1_p = float(row.get("t1") or 0.0)
    if t1_p <= ep:
        t1_p = ep * (1.0 + float(t1_net) + (float(fee_pct) / 100.0))
    t2_p = float(row.get("t2") or 0.0)
    if t2_p <= t1_p:
        t2_p = ep * (1.0 + float(t2_net) + (float(fee_pct) / 100.0))
    sc_n = int(row.get("score", 0))
    resolved_tier = str(btc_tier or "").strip().upper()
    if resolved_tier not in ("BULLISH", "TIER1_MILD", "TIER2_SEVERE", "TIER3_CRASH"):
        resolved_tier = "TIER1_MILD" if btc_bearish else "BULLISH"
    return {
        "symbol": str(row.get("symbol", "")).strip().upper(),
        "exchange": exchange_name,
        "entry": ep,
        "sl": sl_p,
        "t1": t1_p,
        "t2": t2_p,
        "est_hours": row.get("est_hours", 4.0),
        "est_hours_alt": row.get("est_hours_alt", 4.0),
        "score_n": sc_n,
        "score_pts": str(row.get("score_pts", "—")),
        "tier": f"{sc_n}/5",
        "btc_state": "BEARISH" if btc_bearish else "BULLISH",
        "btc_tier": resolved_tier,
        "vol_ratio": row.get("vol_ratio", ""),
        "vol_ratio_1h": row.get("vol_ratio_1h", ""),
        "vol_pct_1h": row.get("vol_pct_1h", ""),
        "passed_filters": row.get("passed_filters", "no"),
        "filter_reason": row.get("filter_reason", "top_mover"),
        "flags": row.get("flags", ""),
        "rsi_15m": row.get("rsi_15m", ""),
        "adx_1h": row.get("adx_1h", ""),
        "atr1h_pct": row.get("atr1h_pct", ""),
        "model_version": row.get("model_version", "v3-20261219"),
    }

_build_top_trade_sig = _build_mover_sig
def _build_top_movers_df(watchlist_coins, exchange_name, last_signals):
    tickers = fetch_24h_tickers(exchange_name)
    if not tickers:
        return pd.DataFrame()

    sig_map = {str(s.get("symbol", "")).upper(): s for s in (last_signals or [])}
    rows = []
    for coin in watchlist_coins:
        sym = str(coin).strip().upper()
        t = tickers.get(sym)
        if not t or t["price"] <= 0 or t["q_vol"] <= 0:
            continue
        s = sig_map.get(sym, {})
        rows.append({
            "symbol": sym,
            "price": t["price"],
            "pct_24h": t["pct_24h"],
            "q_vol": t["q_vol"],
            "score": int(s.get("score", 0)) if s else 0,
            "score_pts": s.get("score_pts", "—"),
            "rsi_15m": s.get("rsi_15m", None),
            "rsi_1h": s.get("rsi_1h", None),
            "adx_1h": s.get("adx_1h", None),
            "vol_ratio": s.get("vol_ratio", None),
            "entry": s.get("entry", t["price"]),
            "sl": s.get("sl", t["price"] * 0.985),
            "t1": s.get("t1", t["price"] * 1.016),
            "t2": s.get("t2", t["price"] * 1.022),
            "est_hours": s.get("est_hours", 4.0),
            "est_hours_alt": s.get("est_hours_alt", 4.0),
            "vol_ratio_1h": s.get("vol_ratio_1h", ""),
            "vol_pct_1h": s.get("vol_pct_1h", ""),
            "passed_filters": s.get("passed_filters", "no"),
            "filter_reason": s.get("filter_reason", "top_mover"),
            "atr1h_pct": s.get("atr1h_pct", ""),
            "model_version": s.get("model_version", "v3-20261219"),
        })

    if not rows:
        return pd.DataFrame()

    base_df = pd.DataFrame(rows)
    top_gain = base_df[base_df["pct_24h"] > 0].sort_values(by="pct_24h", ascending=False).head(15)
    top_loss = base_df[base_df["pct_24h"] < 0].sort_values(by="pct_24h", ascending=True).head(15)
    target_rows = pd.concat([top_gain, top_loss]).drop_duplicates(subset=["symbol"]).to_dict("records")

    enriched_rows = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(_enrich_one_row, rd, exchange_name) for rd in target_rows]
        for f in as_completed(futs):
            enriched_rows.append(f.result())

    return pd.DataFrame(enriched_rows) if enriched_rows else pd.DataFrame()

def _render_mover_table_and_actions(df_sub, mode_key, exchange_name, capital, fee_pct, t1_net, t2_net, btc_bearish, allow_risky, btc_tier="UNKNOWN"):
    if df_sub.empty:
        st.info("اس کیٹیگری میں ابھی کوئی کوائن دستیاب نہیں۔")
        return

    disp_rows = []
    for _, r in df_sub.iterrows():
        p24 = float(r.get("pct_24h", 0))
        p1h = r.get("pct_1h", None)
        p4h = r.get("pct_4h", None)
        p24h_c = r.get("pct_24h_c", p24)
        rsi1h = r.get("rsi_1h", None)
        flags = str(r.get("flags", "")).strip()

        disp_rows.append({
            "Coin": r["symbol"],
            "Price": fmt_price(r["price"]),
            "24h %": f"{p24:+.2f}%",
            "1h %": f"{float(p1h):+.2f}%" if pd.notnull(p1h) else "—",
            "4h %": f"{float(p4h):+.2f}%" if pd.notnull(p4h) else "—",
            "24h Close %": f"{float(p24h_c):+.2f}%" if pd.notnull(p24h_c) else "—",
            "RSI(1h)": f"{float(rsi1h):.1f}" if pd.notnull(rsi1h) else "—",
            "Flags": flags if flags else "—",
            "Score": f"{int(r['score'])}/5 ({r['score_pts']})" if int(r["score"]) > 0 else "—",
            "24h Vol": f"${float(r['q_vol']):,.0f}",
        })

    st.dataframe(pd.DataFrame(disp_rows), use_container_width=True, hide_index=True)

    if btc_bearish and not allow_risky:
        st.warning("⚠️ BTC Guard بیئرش ہے — ٹاپ موورز سے پریکٹس ٹریڈ شروع کرنے کے لیے اوپر Override چیک باکس آن کریں۔")
        return

    st.markdown("##### 🎯 پریکٹس ٹریڈ شروع کریں")
    coin_choices = df_sub["symbol"].tolist()
    sel_coin = st.selectbox("کوائن منتخب کریں:", coin_choices, key=f"tm_sel_{mode_key}")
    sel_row = df_sub[df_sub["symbol"] == sel_coin].iloc[0]

    sig = _build_mover_sig(sel_row, exchange_name, btc_bearish, fee_pct, t1_net, t2_net, btc_tier=btc_tier)

    c1, c2 = st.columns([3, 1.2])
    with c1:
        st.caption(
            f"**{sel_coin}** · `{float(sel_row['pct_24h']):+.2f}%` · `{int(sel_row['score'])}/5` ({sel_row['score_pts']})  |  "
            f"Buy `{fmt_price(sig['entry'])}` | SL `{fmt_price(sig['sl'])}` | T1 `{fmt_price(sig['t1'])}` | T2 `{fmt_price(sig['t2'])}`"
        )
    with c2:
        if st.button("▶ Start practice trade", key=f"tm_btn_{mode_key}", use_container_width=True):
            ok, msg = ps.add_trade(sig, capital, fee_pct, override_used=btc_bearish, source="TOP")
            (st.success if ok else st.warning)(msg)

def render_top_movers_tab(watchlist_coins, exchange_name="Binance", btc_bearish=False, last_signals=None, capital=100.0, fee_pct=0.2, t1_net=0.014, t2_net=0.02, btc_tier="UNKNOWN"):
    st.markdown(f"#### 🚀 Top Movers — Shariah Watchlist ({exchange_name})")
    df_all = _build_top_movers_df(watchlist_coins, exchange_name, last_signals)
    if df_all.empty:
        st.info("ٹاپ موورز ڈیٹا فی الحال دستیاب نہیں۔")
        return

    allow_risky = False
    if btc_bearish:
        allow_risky = st.checkbox("Override BTC Guard for Top Movers practice entries", key="tm_override_btc")

    gainers_df = df_all[df_all["pct_24h"] > 0].sort_values(by="pct_24h", ascending=False).head(15)
    losers_df = df_all[df_all["pct_24h"] < 0].sort_values(by="pct_24h", ascending=True).head(15)

    t_gain, t_loss = st.tabs(["📈 Top Gainers (24h)", "📉 Top Losers (24h)"])
    with t_gain:
        _render_mover_table_and_actions(gainers_df, "gain", exchange_name, capital, fee_pct, t1_net, t2_net, btc_bearish, allow_risky, btc_tier=btc_tier)
    with t_loss:
        _render_mover_table_and_actions(losers_df, "loss", exchange_name, capital, fee_pct, t1_net, t2_net, btc_bearish, allow_risky, btc_tier=btc_tier)
