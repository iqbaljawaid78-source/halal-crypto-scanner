import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from plans_config import EDUCATIONAL_DISCLAIMER, PLANS_CONFIG, get_plan_rules
from ui_layout import HALAL_COINS_LIST
from engine import evaluate_btc_guard
from user_auth import update_customer_plan_or_status, change_customer_password
from academy_signals import render_educational_signals_tab
from spot_sim import (
    get_live_spot_price,
    get_user_portfolio,
    place_buy_order,
    place_sell_order,
    sync_open_sim_orders,
    cancel_sim_order,
)

def _get_portal_css(theme_mode="Dark"):
    is_light = str(theme_mode).strip().lower() == "light"
    if is_light:
        theme_css = """
        .stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"], section.main {
            background-color: #f8fafc !important;
            color: #0f172a !important;
        }
        div[data-testid="stMetric"] {
            background-color: #ffffff !important;
            border: 1px solid #cbd5e1 !important;
            border-radius: 10px !important;
            padding: 10px !important;
        }
        [data-testid="stMetricValue"], [data-testid="stMetricLabel"], p, label, h1, h2, h3, h4, span {
            color: #0f172a !important;
        }
        """
    else:
        theme_css = """
        .stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"], section.main {
            background-color: #0b0e11 !important;
            color: #eaecef !important;
        }
        div[data-testid="stMetric"] {
            background-color: #161a1e !important;
            border: 1px solid #2b3139 !important;
            border-radius: 10px !important;
            padding: 10px !important;
        }
        [data-testid="stMetricValue"] { color: #ffffff !important; }
        [data-testid="stMetricLabel"] { color: #848e9c !important; }
        p, label, h1, h2, h3, h4, span { color: #eaecef !important; }
        button[data-baseweb="tab"] { color: #94a3b8 !important; font-weight: 600 !important; }
        button[data-baseweb="tab"][aria-selected="true"] { color: #f0b90b !important; border-bottom-color: #f0b90b !important; }
        div.stButton > button { background-color: #1e2329 !important; color: #ffffff !important; border: 1px solid #474d57 !important; font-weight: 700 !important; }
        div.stButton > button:hover { border-color: #f0b90b !important; color: #f0b90b !important; }
        input, select, textarea, div[data-baseweb="select"] > div { background-color: #1e2329 !important; color: #ffffff !important; border-color: #2b3139 !important; }
        """

    return f"""
    <style>
    [data-testid="stToolbar"], [data-testid="stHeaderActionElements"], [data-testid="manage-app-button"],
    [data-testid="stStatusWidget"], .stAppDeployButton, div[class*="viewerBadge"],
    a[href*="share.streamlit.io"], #MainMenu, footer {{
        display: none !important;
        visibility: hidden !important;
    }}
    {theme_css}
    .acad-banner {{ background: linear-gradient(135deg, #161a1e 0%, #1e2329 60%, #0b0e11 100%); border: 1px solid rgba(240, 185, 11, 0.55); border-radius: 12px; padding: 14px 20px; margin-bottom: 10px; }}
    .acad-banner-title {{ font-size: 1.40rem; font-weight: 800; color: #f0b90b !important; margin: 0; }}
    .acad-banner-sub {{ color: #eaecef !important; font-size: 0.86rem; margin-top: 3px; }}
    .neon-btc-box {{ background: #0b0e11; border-radius: 10px; padding: 12px 18px; margin-bottom: 10px; display: flex; justify-content: space-between; align-items: center; font-family: 'Courier New', monospace; }}
    .neon-green {{ border: 1.5px solid #0ecb81; box-shadow: 0 0 12px rgba(14, 203, 129, 0.5); color: #0ecb81 !important; }}
    .neon-amber {{ border: 1.5px solid #f0b90b; box-shadow: 0 0 12px rgba(240, 185, 11, 0.5); color: #f0b90b !important; }}
    .neon-red {{ border: 1.5px solid #f6465d; box-shadow: 0 0 12px rgba(246, 70, 93, 0.55); color: #f6465d !important; }}
    .acad-disc {{ background: #161a1e; border-left: 3px solid #f0b90b; border-radius: 6px; padding: 7px 12px; font-size: 0.76rem; color: #cbd5e1 !important; margin-bottom: 12px; }}
    </style>
    """
def _render_live_exchange_widget(symbol, exchange, tf_sel, theme_mode="Dark"):
    is_light = str(theme_mode).strip().lower() == "light"
    bg_c = "#ffffff" if is_light else "#161a1e"
    grid_c = "#e2e8f0" if is_light else "#232830"
    txt_c = "#0f172a" if is_light else "#848e9c"
    sym_low = str(symbol or "BTC").strip().lower()
    sym_up = sym_low.upper()

    widget_html = f"""
    <div style="background:{bg_c}; border:1px solid #2b3139; border-radius:10px; padding:10px; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; color:{txt_c};">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px; padding:0 6px; border-bottom:1px solid {grid_c}; padding-bottom:6px;">
        <div>
          <strong style="font-size:15px; color:#eaecef;">{sym_up}/USDT · {exchange} ({tf_sel})</strong>
          <span style="margin-left:8px; font-size:11px; background:#0ecb8122; color:#0ecb81; border:1px solid #0ecb81; padding:2px 7px; border-radius:10px;">● LIVE BINANCE STREAM</span>
          <span id="ohlc_bar" style="margin-left:10px; font-size:11px; font-family:monospace; color:#94a3b8;">O:— H:— L:— C:—</span>
        </div>
        <div style="font-size:13px;">
          <strong id="live_px" style="font-size:16px; color:#0ecb81;">Loading...</strong>
          <span style="margin-left:10px; color:#f0b90b; font-size:12px;">EMA(20): <b id="ema_val">—</b></span>
          <span style="margin-left:8px; color:#a855f7; font-size:12px;">RSI(14): <b id="rsi_val">—</b></span>
        </div>
      </div>
      <canvas id="klineCanvas" width="960" height="410" style="width:100%; height:410px; display:block; cursor:crosshair;"></canvas>
    </div>
    <script>
    (function() {{
      const sym = "{sym_low}", symUp = "{sym_up}", tf = "{tf_sel}";
      const bg = "{bg_c}", grid = "{grid_c}", txt = "{txt_c}";
      const canvas = document.getElementById("klineCanvas");
      const ctx = canvas.getContext("2d");
      let candles = [], hoverX = -1, hoverY = -1;

      function calcEMA(arr, p) {{
        const k = 2 / (p + 1); let ema = [arr[0]];
        for (let i = 1; i < arr.length; i++) ema.push(arr[i] * k + ema[i - 1] * (1 - k));
        return ema;
      }}
      function calcRSI(arr, p) {{
        let rsi = new Array(arr.length).fill(50), gains = 0, losses = 0;
        for (let i = 1; i <= p && i < arr.length; i++) {{
          let d = arr[i] - arr[i - 1]; if (d >= 0) gains += d; else losses -= d;
        }}
        let avgG = gains / p, avgL = losses / p;
        for (let i = p + 1; i < arr.length; i++) {{
          let d = arr[i] - arr[i - 1];
          avgG = (avgG * (p - 1) + (d > 0 ? d : 0)) / p;
          avgL = (avgL * (p - 1) + (d < 0 ? -d : 0)) / p;
          rsi[i] = 100 - (100 / (1 + (avgL === 0 ? 100 : avgG / avgL)));
        }}
        return rsi;
      }}
      function draw() {{
        if (!candles.length) return;
        const W = canvas.width = canvas.offsetWidth || 960;
        const H = canvas.height = 410;
        ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);

        const padL = 8, padR = 76, pTop = 10, pBot = 250;
        const vTop = 260, vBot = 305, rTop = 315, rBot = 385;
        const chartW = W - padL - padR;

        ctx.strokeStyle = grid; ctx.lineWidth = 1;
        for (let g = 0; g <= 4; g++) {{
          let gy = pTop + g * (pBot - pTop) / 4;
          ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(W - padR, gy); ctx.stroke();
        }}
        [vBot, rTop, (rTop + rBot) / 2, rBot].forEach(gy => {{
          ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(W - padR, gy); ctx.stroke();
        }});
        for (let gx = padL; gx <= W - padR; gx += chartW / 6) {{
          ctx.beginPath(); ctx.moveTo(gx, pTop); ctx.lineTo(gx, rBot); ctx.stroke();
        }}

        let minP = Math.min(...candles.map(c => c.l));
        let maxP = Math.max(...candles.map(c => c.h));
        let padP = (maxP - minP) * 0.06 || maxP * 0.002;
        minP -= padP; maxP += padP;
        const maxV = Math.max(...candles.map(c => c.v)) || 1;

        const closes = candles.map(c => c.c);
        const ema20 = calcEMA(closes, 20);
        const rsi14 = calcRSI(closes, 14);
        const step = chartW / candles.length;
        const bw = Math.max(4, step * 0.80);
        const yP = p => pTop + (maxP - p) / (maxP - minP) * (pBot - pTop);

        candles.forEach((c, i) => {{
          const x = padL + i * step + step / 2;
          const up = c.c >= c.o;
          const col = up ? "#0ecb81" : "#f6465d";
          ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 1.2;
          ctx.beginPath(); ctx.moveTo(x, yP(c.h)); ctx.lineTo(x, yP(c.l)); ctx.stroke();
          const y1 = yP(Math.max(c.o, c.c)), y2 = yP(Math.min(c.o, c.c));
          ctx.fillRect(x - bw / 2, y1, bw, Math.max(1.5, y2 - y1));

          const vh = (c.v / maxV) * (vBot - vTop);
          ctx.globalAlpha = 0.7; ctx.fillRect(x - bw / 2, vBot - vh, bw, vh); ctx.globalAlpha = 1.0;
        }});

        ctx.strokeStyle = "#f0b90b"; ctx.lineWidth = 1.7; ctx.beginPath();
        ema20.forEach((v, i) => {{
          const x = padL + i * step + step / 2;
          if (i === 0) ctx.moveTo(x, yP(v)); else ctx.lineTo(x, yP(v));
        }});
        ctx.stroke();

        ctx.strokeStyle = "#a855f7"; ctx.lineWidth = 1.5; ctx.beginPath();
        rsi14.forEach((v, i) => {{
          const x = padL + i * step + step / 2;
          const yr = rTop + (100 - v) / 100 * (rBot - rTop);
          if (i === 0) ctx.moveTo(x, yr); else ctx.lineTo(x, yr);
        }});
        ctx.stroke();
        const last = candles[candles.length - 1];
        const liveCol = last.c >= last.o ? "#0ecb81" : "#f6465d";
        const ly = yP(last.c);
        ctx.save(); ctx.setLineDash([4, 4]); ctx.strokeStyle = liveCol; ctx.lineWidth = 1.2;
        ctx.beginPath(); ctx.moveTo(padL, ly); ctx.lineTo(W - padR, ly); ctx.stroke(); ctx.restore();

        ctx.fillStyle = liveCol; ctx.fillRect(W - padR + 2, ly - 9, padR - 4, 18);
        ctx.fillStyle = "#ffffff"; ctx.font = "bold 11px monospace";
        ctx.fillText(last.c.toFixed(4), W - padR + 6, ly + 4);

        ctx.fillStyle = txt; ctx.font = "11px monospace";
        for (let g = 0; g <= 4; g++) {{
          let pv = maxP - g * (maxP - minP) / 4;
          ctx.fillText(pv.toFixed(4), W - padR + 6, pTop + g * (pBot - pTop) / 4 + 4);
        }}
        ctx.fillText("70.0", W - padR + 6, rTop + 10); ctx.fillText("30.0", W - padR + 6, rBot);

        let activeC = last;
        if (hoverX >= padL && hoverX <= W - padR && hoverY >= pTop && hoverY <= rBot) {{
          const idx = Math.min(candles.length - 1, Math.max(0, Math.floor((hoverX - padL) / step)));
          activeC = candles[idx];
          const cx = padL + idx * step + step / 2;
          ctx.save(); ctx.setLineDash([3, 3]); ctx.strokeStyle = "#848e9c"; ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(cx, pTop); ctx.lineTo(cx, rBot); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(padL, hoverY); ctx.lineTo(W - padR, hoverY); ctx.stroke(); ctx.restore();
        }}
        document.getElementById("ohlc_bar").textContent = "O:" + activeC.o.toFixed(4) + " H:" + activeC.h.toFixed(4) + " L:" + activeC.l.toFixed(4) + " C:" + activeC.c.toFixed(4);
        const lpEl = document.getElementById("live_px");
        lpEl.textContent = "$" + last.c.toFixed(5); lpEl.style.color = liveCol;
        document.getElementById("ema_val").textContent = "$" + ema20[ema20.length - 1].toFixed(5);
        document.getElementById("rsi_val").textContent = rsi14[rsi14.length - 1].toFixed(1);
      }}

      canvas.addEventListener("mousemove", e => {{ const r = canvas.getBoundingClientRect(); hoverX = e.clientX - r.left; hoverY = e.clientY - r.top; draw(); }});
      canvas.addEventListener("mouseleave", () => {{ hoverX = -1; hoverY = -1; draw(); }});

      fetch("https://api.binance" + ".com/api/v3/klines?symbol=" + symUp + "USDT&interval=" + tf + "&limit=80")
        .then(r => r.json()).then(rows => {{
          candles = rows.map(k => ({{ o: +k[1], h: +k[2], l: +k[3], c: +k[4], v: +k[5] }}));
          draw();
          const ws = new WebSocket("wss://stream.binance" + ".com:9443/ws/" + sym + "usdt@kline_" + tf);
          ws.onmessage = ev => {{
            const msg = JSON.parse(ev.data); if (!msg.k) return;
            const k = msg.k, bar = {{ o: +k.o, h: +k.h, l: +k.l, c: +k.c, v: +k.v }};
            if (k.x) {{ candles.push(bar); if (candles.length > 90) candles.shift(); }}
            else {{ candles[candles.length - 1] = bar; }}
            draw();
          }};
        }});
    }})();
    </script>
    """
    components.html(widget_html, height=465)

def render_learner_portal(user_info):
    if "acad_theme" not in st.session_state:
        st.session_state["acad_theme"] = "Dark"
    if "sim_default_amt" not in st.session_state:
        st.session_state["sim_default_amt"] = 50.0
    if "sim_chart_tf" not in st.session_state:
        st.session_state["sim_chart_tf"] = "1h"

    st.markdown(_get_portal_css(st.session_state["acad_theme"]), unsafe_allow_html=True)

    uname = str(user_info.get("username", "")).strip().lower()
    plan_code = str(user_info.get("plan", "FREE")).strip().upper()
    rules = get_plan_rules(plan_code)
    days_left = int(user_info.get("days_left", 0))

    filled_now = sync_open_sim_orders(uname)
    if filled_now > 0:
        st.success(f"🔔 {filled_now} of your open Limit/Stop-Loss practice orders just filled at live market price!")

    usdt_avail, locked_usdt, holdings, u_orders = get_user_portfolio(uname)

    h1, h2, h3 = st.columns([4, 1, 1])
    with h1:
        st.markdown(
            f"""
            <div class="acad-banner">
                <div class="acad-banner-title">◈ SHARIAH SPOT TRADING ACADEMY</div>
                <div class="acad-banner-sub">Learner: <strong>{user_info.get('full_name', uname)}</strong> · Active Plan: <span style="color:#f0b90b;font-weight:700;">{rules['label']}</span></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with h2:
        st.write("")
        if st.button("🔄 Sync Orders", key="learner_sync_btn", use_container_width=True):
            st.rerun()
    with h3:
        st.write("")
        if st.button("🚪 Sign Out", key="learner_logout_btn", use_container_width=True):
            st.session_state["auth_role"] = None
            st.session_state["learner_user"] = None
            st.rerun()

    btc_safe, btc_tier, btc_status, btc_metrics, _ = evaluate_btc_guard("Binance")
    btc_24h = btc_metrics.get("btc_24h_change", 0.0)
    btc_live = get_live_spot_price("BTC", "Binance")
    neon_cls = "neon-green" if btc_tier == "BULLISH" else ("neon-red" if btc_tier == "TIER3_CRASH" else "neon-amber")
    neon_dot = "🟢" if btc_tier == "BULLISH" else ("🚨" if btc_tier == "TIER3_CRASH" else "🟡")
    st.markdown(
        f"""
        <div class="neon-btc-box {neon_cls}">
            <div>{neon_dot} <strong>BTC DIGITAL PULSE:</strong> {btc_status}</div>
            <div>BTC/USDT: <strong>${btc_live:,.2f}</strong> ({btc_24h:+.2f}% 24h)</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(f'<div class="acad-disc">{EDUCATIONAL_DISCLAIMER}</div>', unsafe_allow_html=True)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("💰 Available Practice USDT", f"${usdt_avail:,.2f}", f"Locked in Orders: ${locked_usdt:,.2f}")
    m2.metric("📦 Subscription Tier", rules["price_label"], f"{days_left} days left")
    m3.metric("🏦 Exchange Feeds", ", ".join(rules["exchanges"]))
    m4.metric("💼 Practice Wallet Cap", f"${rules['virtual_capital']:,.0f}", f"Total Orders: {len(u_orders)}")

    all_coins = [c.strip().upper() for c in HALAL_COINS_LIST.split(",") if c.strip()]
    allowed_coins = all_coins[: int(rules["max_coins"])]

    tab_sigs, tab_sim, tab_hold, tab_audit, tab_lessons, tab_plans, tab_set = st.tabs([
        "📡 Case Studies",
        f"💱 ${rules['virtual_capital']:,.0f} Spot Desk",
        f"💼 Holdings & Orders ({len(holdings)})",
        "📊 My Tracker & Audit",
        "🎓 Curriculum",
        "💎 Plans & Upgrade",
        "⚙️ Settings",
    ])

    with tab_sigs:
        render_educational_signals_tab(plan_code, allowed_coins)

    with tab_sim:
        top_c1, top_c2, top_c3 = st.columns([1.4, 1.4, 1.1])
        ex_buy = top_c1.selectbox("Exchange Feed", rules["exchanges"], key="sim_buy_ex")
        sym_buy = top_c2.selectbox("Halal Spot Asset", allowed_coins, key="sim_buy_sym")
        tf_sel = top_c3.selectbox("Chart Timeframe", ["15m", "1h", "4h"], index=["15m", "1h", "4h"].index(st.session_state["sim_chart_tf"]), key="sim_tf_pick")

        lp_buy = get_live_spot_price(sym_buy, ex_buy)
        _render_live_exchange_widget(sym_buy, ex_buy, tf_sel, theme_mode=st.session_state["acad_theme"])
        st.info("🎓 **Chart Discipline Rule:** Watch the live candles, golden **EMA(20)**, and **RSI(14)** above before entering. Aim for disciplined **1% to 2% net profit** targets and protect capital with a Stop-Loss.")

        b_col, s_col = st.columns(2)
        with b_col:
            st.markdown("#### 🟢 Buy Spot Order (Custom Limit & TP/SL)")
            otype_buy = st.radio("Buy Order Mode", rules["order_types"], horizontal=True, key="sim_buy_type")
            def_amt = min(float(st.session_state["sim_default_amt"]), max(5.0, float(usdt_avail)))
            spend_u = st.number_input("Practice Amount (USDT)", min_value=5.0, max_value=max(5.0, float(usdt_avail)), value=max(5.0, def_amt), step=5.0, key="sim_buy_amt")

            lim_buy = 0.0
            if "LIMIT" in rules["order_types"]:
                default_lim = round(lp_buy * 0.99, 6) if lp_buy > 0 else 0.0
                lim_buy = st.number_input("Custom Buy Limit Price ($)", min_value=0.0, value=default_lim, step=0.0001, format="%.6f", key="sim_buy_lim")

            bc1, bc2 = st.columns(2)
            tp_custom = bc1.number_input("Custom Take-Profit Price ($)", min_value=0.0, value=round(lp_buy * 1.015, 6) if lp_buy > 0 else 0.0, step=0.0001, format="%.6f", key="sim_b_tp")
            sl_custom = bc2.number_input("Custom Stop-Loss Price ($)", min_value=0.0, value=round(lp_buy * 0.985, 6) if lp_buy > 0 else 0.0, step=0.0001, format="%.6f", key="sim_b_sl")

            if st.button("🟢 Place Buy Order", key="sim_buy_submit", use_container_width=True):
                ok, msg = place_buy_order(uname, ex_buy, sym_buy, otype_buy, spend_u, limit_price=lim_buy)
                if ok:
                    if otype_buy == "MARKET" and "LIMIT" in rules["order_types"]:
                        _, _, new_h, _ = get_user_portfolio(uname)
                        h_now = new_h.get((ex_buy, sym_buy.upper()))
                        if h_now and h_now["avail_qty"] > 0:
                            half_q = round(h_now["avail_qty"] * 0.5, 6)
                            if tp_custom > lp_buy and half_q > 0:
                                place_sell_order(uname, ex_buy, sym_buy, "LIMIT", half_q, target_price=tp_custom)
                            if 0 < sl_custom < lp_buy and half_q > 0:
                                place_sell_order(uname, ex_buy, sym_buy, "STOP_LOSS", half_q, target_price=sl_custom)
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)
        with s_col:
            st.markdown("#### 🔴 Manual Sell Spot Order (Custom TP & SL)")
            if not holdings:
                st.info("No spot holdings available yet. Place a Buy order on the left to begin practicing.")
            else:
                hold_keys = list(holdings.keys())
                sel_hk = st.selectbox(
                    "Select Holding to Sell",
                    hold_keys,
                    format_func=lambda k: f"{k[1]} ({k[0]}) — Avail: {holdings[k]['avail_qty']:.4f}",
                    key="sim_sell_pick",
                )
                h_info = holdings[sel_hk]
                lp_sell = get_live_spot_price(sel_hk[1], sel_hk[0])
                base_ref = h_info["avg_buy"] if h_info["avg_buy"] > 0 else lp_sell
                st.caption(f"Avg Buy: **${h_info['avg_buy']:,.6f}** · Live: **${lp_sell:,.6f}** · Avail: **{h_info['avail_qty']:.4f} {sel_hk[1]}**")

                pct_sell = st.select_slider("Sell Allocation %", options=[25, 50, 75, 100], value=50, key="sim_sell_pct")
                sell_qty = round(h_info["avail_qty"] * (pct_sell / 100.0), 6)
                st.caption(f"Order Quantity: **{sell_qty:.6f} {sel_hk[1]}**")

                otype_sell = st.radio("Sell Order Mode", rules["order_types"], horizontal=True, key="sim_sell_type")
                sc_p1, sc_p2 = st.columns(2)
                def_tp = round(base_ref * 1.015, 6) if base_ref > 0 else 0.0
                def_sl = round(lp_sell * 0.985, 6) if lp_sell > 0 else 0.0
                custom_tp_s = sc_p1.number_input("Custom Sell Limit / TP ($)", min_value=0.0, value=def_tp, step=0.0001, format="%.6f", key="sim_sell_tp")
                custom_sl_s = sc_p2.number_input("Custom Stop-Loss Price ($)", min_value=0.0, value=def_sl, step=0.0001, format="%.6f", key="sim_sell_sl")

                tgt_sell = custom_tp_s if otype_sell == "LIMIT" else (custom_sl_s if otype_sell == "STOP_LOSS" else 0.0)
                if st.button("🔴 Place Sell Order", key="sim_sell_submit", use_container_width=True, disabled=(sell_qty <= 0)):
                    ok, msg = place_sell_order(uname, sel_hk[0], sel_hk[1], otype_sell, sell_qty, target_price=tgt_sell)
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

    with tab_hold:
        st.markdown("#### 💼 Active Spot Holdings")
        if holdings:
            h_rows = []
            for (ex_n, sym_n), hv in holdings.items():
                cur_p = get_live_spot_price(sym_n, ex_n)
                cur_val = hv["qty"] * cur_p if cur_p > 0 else hv["cost_usdt"]
                unr_pnl = cur_val - hv["cost_usdt"]
                h_rows.append({
                    "Exchange": ex_n, "Coin": sym_n, "Total Qty": round(hv["qty"], 6),
                    "Available Qty": round(hv["avail_qty"], 6), "Avg Buy ($)": round(hv["avg_buy"], 6),
                    "Live Price ($)": round(cur_p, 6), "Value ($)": round(cur_val, 2), "Unrealized PnL ($)": f"{unr_pnl:+.2f}",
                })
            st.dataframe(pd.DataFrame(h_rows), use_container_width=True, hide_index=True)
        else:
            st.info("No active spot holdings.")

        st.markdown("#### 📜 Open & Completed Practice Orders")
        if not u_orders.empty:
            open_ords = u_orders[u_orders["status"].astype(str).str.upper() == "OPEN"]
            if not open_ords.empty:
                st.markdown("**⏳ Open Limit / Stop-Loss Orders:**")
                for _, orow in open_ords.iterrows():
                    oc1, oc2 = st.columns([4, 1])
                    oc1.write(f"`{orow['order_id']}` | **{orow['side']} {orow['order_type']}** {orow['qty']} {orow['symbol']} ({orow['exchange']}) @ `${orow['limit_price']}`")
                    if oc2.button("❌ Cancel", key=f"can_{orow['order_id']}"):
                        ok, msg = cancel_sim_order(uname, orow["order_id"])
                        (st.success if ok else st.warning)(msg)
                        st.rerun()
            st.dataframe(u_orders.iloc[::-1], use_container_width=True, hide_index=True)
        else:
            st.info("No practice orders placed yet.")

    with tab_audit:
        st.markdown("#### 📊 Personal Signal Tracker & Performance Audit")
        if u_orders.empty:
            st.info("Place and close practice trades on the Spot Desk to generate your performance audit.")
        else:
            filled_sells = u_orders[(u_orders["side"].astype(str).str.upper() == "SELL") & (u_orders["status"].astype(str).str.upper() == "FILLED")]
            total_fees = pd.to_numeric(u_orders["fee_usdt"], errors="coerce").fillna(0.0).sum()
            wins, losses, net_realized = 0, 0, 0.0
            for note_s in filled_sells["note"].astype(str):
                if "PnL:" in note_s:
                    try:
                        val_p = float(note_s.split("PnL:")[1].replace("$", "").strip())
                        net_realized += val_p
                        if val_p > 0:
                            wins += 1
                        elif val_p < 0:
                            losses += 1
                    except Exception:
                        pass
            tot_closed = wins + losses
            win_rate = (wins / tot_closed * 100.0) if tot_closed > 0 else 0.0

            a1, a2, a3, a4 = st.columns(4)
            a1.metric("Closed Sell Trades", f"{tot_closed}", f"Wins: {wins} · Losses: {losses}")
            a2.metric("Resolved Win Rate", f"{win_rate:.1f}%")
            a3.metric("Net Realized PnL", f"${net_realized:+.2f}")
            a4.metric("Total Practice Fees", f"${total_fees:.2f}")
            st.dataframe(u_orders.iloc[::-1], use_container_width=True, hide_index=True)

    with tab_lessons:
        st.markdown("#### 🎓 Academy Curriculum & Shariah Spot Principles")
        with st.expander("📘 Lesson 1: Shariah-Compliant Spot vs. Leveraged Futures", expanded=True):
            st.write("In Spot trading, you acquire direct ownership of the underlying digital asset without debt, interest, or leveraged derivatives. This academy exclusively teaches 100% Spot execution.")
        with st.expander("📗 Lesson 2: Reading Live Candlesticks, EMA(20) & RSI(14)", expanded=True):
            st.write("Green candles closing above the golden EMA(20) line with healthy RSI(14) momentum signal constructive strength. Red candles below EMA(20) warn you to wait patiently.")
        with st.expander("📙 Lesson 3: Securing 1%–2% Disciplined Profits & Break-Even", expanded=True):
            st.write("Securing a consistent 1% to 2% net profit via Limit Sell orders—and moving Stop-Loss to Break-Even once price approaches Target 1—compounds capital safely over time.")
        st.divider()
        st.markdown(f"**🪙 Permitted Halal Spot Assets in Your Plan ({len(allowed_coins)}):**")
        st.write(", ".join(allowed_coins))

    with tab_plans:
        st.markdown("#### 💎 Educational Academy Plans & Enrollment")
        st.caption("Choose the learning tier that fits your pace — all plans are strictly educational practice environments.")
        p_rows = [
            {"Plan": pv["label"], "Fee / Duration": pv["price_label"], "Practice Wallet": f"${pv['virtual_capital']:,.0f}",
             "Exchanges": ", ".join(pv["exchanges"]), "Order Types": ", ".join(pv["order_types"]), "Highlights": pv["description"]}
            for pv in PLANS_CONFIG.values()
        ]
        st.dataframe(pd.DataFrame(p_rows), use_container_width=True, hide_index=True)
        st.info("💳 **Enrollment & Upgrades:** Contact official Academy Support with your username and chosen plan tier to activate or upgrade your account.")

    with tab_set:
        st.markdown("#### ⚙️ Learner Preferences & Account Settings")
        sc1, sc2 = st.columns(2)
        with sc1:
            st.markdown("**🌓 Display Theme (Day / Night Mode)**")
            theme_pick = st.radio(
                "Select Interface Mode",
                ["Dark", "Light"],
                index=["Dark", "Light"].index(st.session_state["acad_theme"]),
                horizontal=True,
                key="set_theme_radio",
            )
            if theme_pick != st.session_state["acad_theme"]:
                st.session_state["acad_theme"] = theme_pick
                st.rerun()

            st.divider()
            st.markdown("**🎛️ Practice Desk Defaults**")
            new_def_amt = st.number_input("Default Order Size (USDT)", min_value=5.0, max_value=float(rules["virtual_capital"]), value=float(st.session_state["sim_default_amt"]), step=5.0, key="set_def_amt")
            new_def_tf = st.selectbox("Default Chart Timeframe", ["15m", "1h", "4h"], index=["15m", "1h", "4h"].index(st.session_state["sim_chart_tf"]), key="set_def_tf")
            if st.button("💾 Save Desk Preferences", key="save_desk_prefs"):
                st.session_state["sim_default_amt"] = new_def_amt
                st.session_state["sim_chart_tf"] = new_def_tf
                st.success("Preferences saved for this session.")

            if rules.get("can_reset_wallet"):
                st.divider()
                st.markdown("**🔄 Reset Practice Wallet**")
                st.caption(f"Restore your practice balance back to ${rules['virtual_capital']:,.0f} USDT.")
                if st.button(f"Reset Wallet to ${rules['virtual_capital']:,.0f}", key="set_reset_wal_btn"):
                    ok_r, msg_r = update_customer_plan_or_status(uname, reset_wallet=True)
                    (st.success if ok_r else st.error)(msg_r)
                    st.rerun()

        with sc2:
            st.markdown("**🔐 Change Account Password**")
            old_pw = st.text_input("Current Password", type="password", key="set_old_pw")
            new_pw = st.text_input("New Password (min 4 chars)", type="password", key="set_new_pw")
            if st.button("🔑 Update Password", key="set_upd_pw_btn"):
                ok_p, msg_p = change_customer_password(uname, old_pw, new_pw)
                (st.success if ok_p else st.error)(msg_p)
