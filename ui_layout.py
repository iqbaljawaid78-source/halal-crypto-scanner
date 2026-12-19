import streamlit as st

HALAL_COINS_LIST = (
    "BTC, BNB, EPS, REEF, DF, UNI, COTI, TROY, REN, S, BURGER, CTSI, AION, BEL, UMA, "
    "PERL, FLM, RUNE, ERN, FRONT, GRT, BLZ, LPT, AUDIO, LAZIO, POL, POLY, ICX, MASK, "
    "AMPL, MITH, AXS, SLP, ONG, ONT, NBS, NKN, KEY, PNT, ETH, ETC, LTC, ALGO, DASH, "
    "UFT, CVC, HTR, POLC, ICP, CAKE, MBOX, ATOM, MANA, SAND, POLS, MTL, TKO, PHA, MDX, "
    "FLOW, CKB, AUCTION, UTK, FET, FIS, DOCK, VOXEL, DOT, DOGE, LSK, 1INCH, KP3R, XEM, "
    "ILV, VANRY, JOE, OM, WAN, ACA, ACH, PENDLE, ID, BAR, FIDA, ADA, ADX, AERGO, AGLD, "
    "ALICE, ALPINE, AMB, AMP, ANKR, ANT, APE, API3, APT, ARB, ARDR, ARKM, SOL, BCH, WIN, "
    "DATA, SYS, CYBER, WOO, MC, PYR, TORN, CHZ, QI, INJ, ARPA, AR, ASTR, AST, ATA, AVA, "
    "AVAX, ARK, BAKE, BAL, BAND, BAT, BETH, BICO, BIDR, BIFI, BNX, STORJ, EDU, EGLD, XRP, "
    "TRX, HBAR, OAX, NEAR, C98, VET, LUNA, LUNC, IQ, LOOM, GFT, LTO, IMX, BSW, BTS, BTT, "
    "CELO, CELR, CFX, OP, SUI, TRB, GALA, NTRN, CHR, CLV, COS, CRV, CTK, CTXC, DAR, DCR, "
    "DEGO, DENT, DEXE, DGB, DIA, DODO, DREP, DUSK, ELF, ENJ, ENS, EOS, EPX, OGN, FARM, "
    "FIL, FIO, FIRO, FLOKI, FLUX, LBR, PYTH, CLORE, FRAX, GLM, GLMR, GMT, GST, LINA, "
    "GNO, GTC, HFT, HIGH, SNX, JASMY, IOTA, ORN, VRA, HIVE, HOOK, HOT, IDEX, IDRT, IOST, "
    "IRIS, IOTX, ACE, SATOX, ZIG, JST, JTO, KAVA"
)

REMOVED_COINS = ()

def apply_theme():
    st.markdown("""
    <style>
    @import url('https://googleapis.com');
    html, body, [class*="css"] { font-family: 'Plus Jakarta Sans', sans-serif !important; }
    code, .mono { font-family: 'JetBrains Mono', monospace !important; }
    .ticker-wrap { width: 100%; overflow: hidden; background: linear-gradient(90deg, #064e3b 0%, #0f172a 50%, #1e3a8a 100%); border: 1px solid #10b981; border-radius: 10px; padding: 10px 0; margin-bottom: 18px; box-shadow: 0 4px 12px rgba(16, 185, 129, 0.15); }
    .ticker-move { display: inline-block; white-space: nowrap; animation: ticker 28s linear infinite; color: #ecfdf5; font-size: 13.5px; font-weight: 600; }
    .ticker-move:hover { animation-play-state: paused; }
    @keyframes ticker { 0% { transform: translateX(100%); } 100% { transform: translateX(-100%); } }
    .kpi-box-green { background: linear-gradient(135deg, #064e3b, #0f172a); border-left: 4px solid #10b981; border-radius: 10px; padding: 14px 18px; }
    .kpi-box-blue { background: linear-gradient(135deg, #1e3a8a, #0f172a); border-left: 4px solid #38bdf8; border-radius: 10px; padding: 14px 18px; }
    .kpi-box-amber { background: linear-gradient(135deg, #78350f, #0f172a); border-left: 4px solid #f59e0b; border-radius: 10px; padding: 14px 18px; }
    .kpi-label { color: #cbd5e1; font-size: 12px; text-transform: uppercase; letter-spacing: 0.6px; }
    .kpi-val { color: #ffffff; font-size: 19px; font-weight: 700; margin-top: 4px; }
    </style>
    """, unsafe_allow_html=True)

def render_ticker(exchange, btc_status, t1, t2):
    txt = f"🟢 EXCHANGE: {exchange.upper()}  |  🛡️ BTC GUARD: {btc_status}  |  ⚡ ATR STOP-LOSS & +1.0% BREAKEVEN  |  🎯 NET TARGETS: T1 +{t1*100:.2f}% / T2 +{t2*100:.2f}%  |  ✨ SHARIAH SPOT TERMINAL"
    st.markdown(f"<div class='ticker-wrap'><div class='ticker-move'>{txt}</div></div>", unsafe_allow_html=True)

def render_kpis(btc_status, t1, t2, capital, losses):
    k1, k2, k3 = st.columns(3)
    k1.markdown(f"<div class='kpi-box-green'><div class='kpi-label'>BTC Market Guard</div><div class='kpi-val'>{btc_status}</div></div>", unsafe_allow_html=True)
    k2.markdown(f"<div class='kpi-box-blue'><div class='kpi-label'>Net Profit Targets</div><div class='kpi-val'>T1: +{t1*100:.2f}% &nbsp;|&nbsp; T2: +{t2*100:.2f}%</div></div>", unsafe_allow_html=True)
    k3.markdown(f"<div class='kpi-box-amber'><div class='kpi-label'>Capital & Daily Risk</div><div class='kpi-val'>${capital:.0f} USDT &nbsp;|&nbsp; SL: {losses}/2</div></div>", unsafe_allow_html=True)
