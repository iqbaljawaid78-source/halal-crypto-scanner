def enrich(rows, btc_chg24, min_vol=1_000_000):
    """rows: ہر قطار ایک dict: symbol, price, chg24, vol_usdt, high24, low24"""
    out = []
    for r in rows:
        r = dict(r)
        p, hi, lo = r["price"], r["high24"], r["low24"]
        r["vs_btc"] = r["chg24"] - btc_chg24
        r["from_high"] = (p / hi - 1) * 100 if hi else None   # ہمیشہ صفر یا منفی
        r["from_low"] = (p / lo - 1) * 100 if lo else None
        flags = []
        if r["vol_usdt"] < min_vol:
            flags.append("thin")          # کم ٹریڈنگ
        if r["from_high"] is not None and r["from_high"] <= -15:
            flags.append("spike-fade")    # چوٹی سے بہت نیچے آ چکا
        if r["from_low"] is not None and r["from_low"] >= 25:
            flags.append("extended")      # پہلے ہی بہت چڑھ چکا
        r["flags"] = " ".join(flags)
        out.append(r)
    return out
