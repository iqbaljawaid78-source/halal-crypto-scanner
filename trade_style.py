import pandas as pd

GREEN = "background-color:#d7f5e3;color:#0b6b3a;font-weight:600"
RED = "background-color:#fde0e0;color:#a11a1a;font-weight:600"
GRAY = "background-color:#eceff1;color:#455a64"
BLUE = "background-color:#e3f0ff;color:#1a4f9c"

LEGEND = ("✅ Target hit · ❌ Stop-loss · ⏳ Open · "
          "⌛ Expired (🟢 profit / 🔴 loss) · 📡 No data")

def status_badge(status, pnl=None):
    s = str(status).strip().upper()
    if s == "OPEN":
        return "⏳ OPEN"
    if s == "NO_DATA":
        return "📡 NO_DATA"
    if s.startswith("TP") or s == "WIN":
        return f"✅ {status}"
    if s in ("SL", "LOSS"):
        return f"❌ {status}"
    if s == "EXPIRED":
        try:
            p = float(pnl)
            return ("🟢 " if p > 0 else "🔴 " if p < 0 else "⚪ ") + "EXPIRED"
        except (TypeError, ValueError):
            return "⌛ EXPIRED"
    return str(status)

def _status_color(v):
    t = str(v)
    if t.startswith(("✅", "🟢")):
        return GREEN
    if t.startswith(("❌", "🔴")):
        return RED
    if t.startswith("⏳"):
        return BLUE
    return GRAY if t.strip() else ""

def _pnl_color(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return ""
    return GREEN if x > 0 else RED if x < 0 else GRAY

def _apply_map(sty, fn, cols):
    f = getattr(sty, "map", None) or sty.applymap
    return f(fn, subset=cols)

def style_trades(df, status_pnl=(), pnl_cols=(), lead_col=None, lead_pnl=None):
    out = df.copy().reset_index(drop=True)
    for s_col, p_col in status_pnl:
        if s_col in out.columns:
            pnl = out[p_col] if p_col in out.columns else [None] * len(out)
            out[s_col] = [status_badge(s, p) for s, p in zip(out[s_col], pnl)]

    sty = out.style
    for s_col, _ in status_pnl:
        if s_col in out.columns:
            sty = _apply_map(sty, _status_color, [s_col])
    cols = [c for c in pnl_cols if c in out.columns]
    if cols:
        sty = _apply_map(sty, _pnl_color, cols)
    if lead_col in out.columns and lead_pnl in out.columns:
        colors = [_pnl_color(v) for v in out[lead_pnl]]
        sty = sty.apply(lambda s: colors, subset=[lead_col])
    return sty
