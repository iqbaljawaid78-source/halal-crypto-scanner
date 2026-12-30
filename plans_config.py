EDUCATIONAL_DISCLAIMER = (
    "📚 تعلیمی و تربیتی ماحول (Educational Sandbox Only): "
    "یہ پلیٹ فارم صرف حلال اسپاٹ مارکیٹ کے اصول، بریک آؤٹ اسٹرکچر، رسک مینجمنٹ اور دستی آرڈر لگانے کا طریقہ سکھانے کے لیے ہے۔ "
    "اس میں شامل تمام تعلیمی سیٹ اپس اور ورچوئل والیٹ محض سیکھنے کے لیے ہیں — انہیں مالی مشورہ یا پیشہ ورانہ ضمانت نہ سمجھا جائے۔"
)

PLANS_CONFIG = {
    "FREE": {
        "label": "🆓 فری تعلیمی پلان (Free — 7 Days)",
        "price_label": "Free (7 Days)",
        "duration_days": 7,
        "virtual_capital": 300.0,
        "max_coins": 20,
        "daily_quotas": {"optimal": 1, "top_movers": 1, "momentum": 1, "rs": 0},
        "exchanges": ["Binance"],
        "order_types": ["MARKET"],
        "has_rs": False,
        "has_audit": False,
        "can_reset_wallet": False,
        "description": "$300 مشق والیٹ | روزانہ 3 تعلیمی سیٹ اپس (1 Optimal + 1 Top Mover + 1 Momentum) | Binance اسپاٹ۔",
    },
    "MONTHLY_20": {
        "label": "📅 ماہانہ اسٹارٹر ($20 / Month)",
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
        "description": "$500 مشق والیٹ | روزانہ 15 سیٹ اپس (5 Optimal + 5 Top Movers + 5 Momentum) | تینوں ایکسچینجز + Limit/Stop-Loss۔",
    },
    "MONTHLY_50": {
        "label": "🚀 ماہانہ پرو ($50 / Month)",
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
        "description": "$1,000 مشق والیٹ | لامحدود سیٹ اپس + BTC-Independent Strength | تینوں ایکسچینجز + مکمل ذاتی آڈٹ۔",
    },
    "YEARLY_500": {
        "label": "🏆 سالانہ وی آئی پی ($500 / Year)",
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
        "description": "$5,000 مشق والیٹ | سال بھر لامحدود سیٹ اپس + BTC-Independent Strength | تینوں ایکسچینجز + مکمل تعلیمی آڈٹ۔",
    },
}

def get_plan_rules(plan_code):
    code = str(plan_code or "FREE").strip().upper()
    if code == "MONTHLY":
        code = "MONTHLY_20"
    elif code == "YEARLY":
        code = "YEARLY_500"
    return PLANS_CONFIG.get(code, PLANS_CONFIG["FREE"])
