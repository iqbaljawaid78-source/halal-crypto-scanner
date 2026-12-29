EDUCATIONAL_DISCLAIMER = (
    "📚 تعلیمی و تربیتی ماحول (Educational Sandbox Only): "
    "یہ پلیٹ فارم صرف اسپاٹ مارکیٹ کے اصول، رسک مینجمنٹ اور آرڈر لگانے کا عملی طریقہ سکھانے کے لیے ہے۔ "
    "اس میں شامل تمام سگنلز، قیمتیں اور $300 ورچوئل والیٹ محض تعلیمی مشق کے لیے ہیں — "
    "انہیں کسی قسم کا مالی مشورہ یا پیشہ ورانہ رائے نہ سمجھا جائے۔"
)

PLANS_CONFIG = {
    "FREE": {
        "label": "🆓 فری تعلیمی پلان (Free Trial)",
        "duration_days": 7,
        "virtual_capital": 300.0,
        "max_coins": 15,
        "max_total_trades": 15,
        "exchanges": ["Binance"],
        "order_types": ["MARKET"],
        "can_reset_wallet": False,
        "description": "7 دن کی بنیادی مشق: ٹاپ 15 حلال کوائنز، Binance اسپاٹ قیمتیں اور مارکیٹ آرڈرز۔",
    },
    "MONTHLY": {
        "label": "📅 ماہانہ تعلیمی پلان (Monthly Learner)",
        "duration_days": 30,
        "virtual_capital": 300.0,
        "max_coins": 999,
        "max_total_trades": 9999,
        "exchanges": ["Binance", "KuCoin", "MEXC"],
        "order_types": ["MARKET", "LIMIT", "STOP_LOSS"],
        "can_reset_wallet": True,
        "description": "30 دن کی مکمل مشق: مکمل حلال فہرست، تینوں ایکسچینجز، Limit/Stop-Loss آرڈرز اور والیٹ ری سیٹ۔",
    },
    "YEARLY": {
        "label": "🏆 سالانہ پرو تعلیمی پلان (Yearly Pro Learner)",
        "duration_days": 365,
        "virtual_capital": 300.0,
        "max_coins": 999,
        "max_total_trades": 99999,
        "exchanges": ["Binance", "KuCoin", "MEXC"],
        "order_types": ["MARKET", "LIMIT", "STOP_LOSS"],
        "can_reset_wallet": True,
        "description": "365 دن کی مکمل رسائی: تمام فیچرز، لامحدود مشق اور تفصیلی تعلیمی کارکردگی تجزیہ۔",
    },
}

def get_plan_rules(plan_code):
    code = str(plan_code or "FREE").strip().upper()
    return PLANS_CONFIG.get(code, PLANS_CONFIG["FREE"])
