import streamlit as st
from datetime import datetime, timezone, timedelta

HALAL_COINS_LIST = (
    "BTC, ETH, BNB, SOL, XRP, ADA, AVAX, DOT, LINK, TON, "
    "TRX, ATOM, NEAR, APT, SUI, ARB, OP, POL, RENDER, FET, "
    "INJ, SEI, TIA, STX, IMX, ALGO, VET, XLM, HBAR, ICP, "
    "FIL, GRT, AAVE, UNI, MKR, LDO, CRV, SNX, COMP, ENS, "
    "SAND, MANA, AXS, GALA, CHZ, ENJ, FLOW, EGLD, THETA, XTZ, "
    "EOS, KAVA, ROSE, ZIL, ONE, CELO, QTUM, ICX, ONT, ZRX, "
    "BAT, LRC, SKL, ANKR, STORJ, OCEAN, AGIX, WLD, ARKM, PENDLE, "
    "JUP, PYTH, WIF, BONK, PEPE, FLOKI, SHIB, DOGE, LTC, BCH, "
    "ETC, XMR, ZEC, DASH, NEO, WAVES, KSM, RUNE, OSMO, JUNO, "
    "SCRT, AKT, MINA, ASTR, GLMR, MOVR, CFX, ACH, COTI, DENT, "
    "HOT, IOST, IOTA, JST, KNC, LPT, MASK, MTL, NKN, OGN, "
    "OMG, PAXG, PEOPLE, PERP, PHA, POND, POWR, PUNDIX, QNT, RAD, "
    "RARE, RAY, REEF, REN, REQ, RLC, RSR, RVN, SC, SFP, "
    "SLP, SPELL, SSV, STEEM, STG, SUN, SUPER, SUSHI, SXP, SYN"
)

def apply_theme():
    st.markdown(
        """
        <style>
[data-testid="stToolbar"], [data-testid="stHeaderActionElements"], [data-testid="manage-app-button"], .stAppDeployButton, #MainMenu, footer {display: none !important; visibility: hidden !important;}
        @import url('https://googleapis.com');

        /* Faiz Lahori Nastaliq (local) -> Noto Nastaliq Urdu (web) + automatic RTL per paragraph */
        p, li, label, .stMarkdown, [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p, [data-testid="stAlert"] {
            font-family: 'Faiz Lahori Nastaliq', 'Jameel Noori Nastaliq', 'Noto Nastaliq Urdu', -apple-system, BlinkMacSystemFont, sans-serif !important;
            unicode-bidi: plaintext !important;
            text-align: start !important;
            line-height: 2.15 !important;
        }

        /* Bold, prominent Nastaliq styling for Urdu warning & disclaimer alerts */
        [data-testid="stAlert"] p {
            font-family: 'Faiz Lahori Nastaliq', 'Jameel Noori Nastaliq', 'Noto Nastaliq Urdu', serif !important;
            unicode-bidi: plaintext !important;
            text-align: start !important;
            font-size: 1.15rem !important;
            font-weight: 700 !important;
            line-height: 2.35 !important;
        }

        /* Keep numbers, metrics, tables, and code blocks crisp LTR */
        code, pre, [data-testid="stMetricValue"], [data-testid="stMetricDelta"], [data-testid="stDataFrame"] {
            direction: ltr !important;
            text-align: left !important;
            font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace !important;
            line-height: 1.4 !important;
        }

        .ticker-bar {
            background: linear-gradient(90deg, #0f172a 0%, #1e293b 100%);
            color: #f8fafc;
            padding: 8px 14px;
            border-radius: 8px;
            font-size: 0.86rem;
            margin-bottom: 10px;
            border: 1px solid #334155;
            direction: ltr;
            text-align: left;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

def render_ticker(exchange, btc_status, t1_net, t2_net):
    pkt = datetime.now(timezone(timedelta(hours=5))).strftime("%d-%b-%Y %H:%M PKT")
    st.markdown(
        f"<div class='ticker-bar'>◈ <b>{exchange}</b> &nbsp;|&nbsp; {btc_status} &nbsp;|&nbsp; "
        f"Targets: <b>T1 +{t1_net*100:.2f}%</b> · <b>T2 +{t2_net*100:.2f}%</b> &nbsp;|&nbsp; {pkt}</div>",
        unsafe_allow_html=True,
    )

def render_kpis(btc_status, t1_net, t2_net, capital, losses_today):
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Market Regime", "BTC Safe" if "BULLISH" in str(btc_status).upper() else "Caution / Locked")
    c2.metric("Target 1 / Target 2", f"+{t1_net*100:.2f}% / +{t2_net*100:.2f}%")
    c3.metric("Practice Capital", f"${capital:,.0f}")
    c4.metric("Daily SL Counter", f"{losses_today} / 2")
