EDUCATIONAL_DISCLAIMER = (
    "📚 Educational & Simulation Sandbox Only: "
    "This academy teaches Shariah-compliant spot market principles, breakout structure, risk management, "
    "and manual order execution using virtual practice funds. Nothing here is financial advice or a profit guarantee."
)

PLANS_CONFIG = {
    "FREE": {
        "label": "🆓 Free Trial (7 Days)",
        "price_label": "Free · 7 Days",
        "duration_days": 7,
        "virtual_capital": 300.0,
        "max_coins": 20,
        "daily_quotas": {"optimal": 1, "top_movers": 1, "momentum": 1, "rs": 0},
        "exchanges": ["Binance"],
        "order_types": ["MARKET"],
        "has_rs": False,
        "has_audit": False,
        "can_reset_wallet": False,
        "description": "$300 Practice Wallet · 3 Daily Case Studies (1 Optimal + 1 Top Mover + 1 Momentum) · Binance Spot.",
    },
    "MONTHLY_20": {
        "label": "📅 Monthly Starter ($20 / Month)",
        "price_label": "$20 / Month",
        "duration_days": 30,
        "virtual_capital": 500.0,
        "max_coins": 999,
        "daily_quotas": {"optimal": 5, "top_movers": 5, "momentum": 5, "rs": 0},
        "exchanges": ["Binance", "KuCoin", "MEXC"],
        "order_types": ["MARKET", "LIMIT", "STOP_LOSS"],
        "has_rs": False,
        "has_audit": True,
        "can_reset_wallet": True,
        "description": "$500 Practice Wallet · 15 Daily Case Studies (5 Optimal + 5 Top Movers + 5 Momentum) · All 3 Exchanges + Limit/Stop-Loss.",
    },
    "MONTHLY_50": {
        "label": "🚀 Monthly Pro ($50 / Month)",
        "price_label": "$50 / Month",
        "duration_days": 30,
        "virtual_capital": 1000.0,
        "max_coins": 999,
        "daily_quotas": {"optimal": 999, "top_movers": 999, "momentum": 999, "rs": 999},
        "exchanges": ["Binance", "KuCoin", "MEXC"],
        "order_types": ["MARKET", "LIMIT", "STOP_LOSS"],
        "has_rs": True,
        "has_audit": True,
        "can_reset_wallet": True,
        "description": "$1,000 Practice Wallet · Unlimited Case Studies + BTC-Independent Strength · All 3 Exchanges + Personal Audit.",
    },
    "YEARLY_500": {
        "label": "🏆 Yearly VIP ($500 / Year)",
        "price_label": "$500 / Year",
        "duration_days": 365,
        "virtual_capital": 5000.0,
        "max_coins": 999,
        "daily_quotas": {"optimal": 999, "top_movers": 999, "momentum": 999, "rs": 999},
        "exchanges": ["Binance", "KuCoin", "MEXC"],
        "order_types": ["MARKET", "LIMIT", "STOP_LOSS"],
        "has_rs": True,
        "has_audit": True,
        "can_reset_wallet": True,
        "description": "$5,000 Practice Wallet · Full-Year Unlimited Case Studies + BTC-Independent Strength · All 3 Exchanges + Full Audit.",
    },
}

def get_plan_rules(plan_code):
    code = str(plan_code or "FREE").strip().upper()
    if code == "MONTHLY":
        code = "MONTHLY_20"
    elif code == "YEARLY":
        code = "YEARLY_500"
    return PLANS_CONFIG.get(code, PLANS_CONFIG["FREE"])
