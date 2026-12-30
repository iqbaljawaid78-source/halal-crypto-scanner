import os
import hashlib
import secrets
from datetime import datetime, timezone, timedelta
import pandas as pd
import paper_store as ps
from plans_config import get_plan_rules

USERS_FILE = "sim_users.csv"
USER_COLS = [
    "username",
    "full_name",
    "password_hash",
    "plan",
    "status",
    "created_at",
    "expires_at",
    "wallet_usdt",
    "notes",
]

def _hash_password(plain_pw, salt=None):
    if not salt:
        salt = secrets.token_hex(8)
    digest = hashlib.sha256(f"{salt}:{plain_pw}".encode("utf-8")).hexdigest()
    return f"{salt}${digest}"

def _verify_password(plain_pw, stored_hash):
    s = str(stored_hash or "").strip()
    if "$" not in s:
        return False
    salt, _ = s.split("$", 1)
    return secrets.compare_digest(_hash_password(plain_pw, salt=salt), s)

def load_users():
    is_gs, _ = ps.get_storage_status()
    if is_gs:
        try:
            ws = ps._open_named_worksheet("users", USER_COLS, default_rows=200)
            headers, rows = ps._ensure_headers(ws, USER_COLS)
            if not rows:
                return pd.DataFrame(columns=USER_COLS)
            hlen = len(headers)
            padded = [(r + [""] * (hlen - len(r)))[:hlen] for r in rows]
            raw = pd.DataFrame(padded, columns=headers)
            for c in USER_COLS:
                if c not in raw.columns:
                    raw[c] = ""
            return raw[USER_COLS].copy()
        except Exception:
            return pd.DataFrame(columns=USER_COLS)
    if os.path.exists(USERS_FILE):
        try:
            raw = pd.read_csv(USERS_FILE, dtype=str, keep_default_na=False)
            for c in USER_COLS:
                if c not in raw.columns:
                    raw[c] = ""
            return raw[USER_COLS].copy()
        except Exception:
            pass
    return pd.DataFrame(columns=USER_COLS)

def _save_all_users(df_users):
    out = df_users.copy()
    for c in USER_COLS:
        if c not in out.columns:
            out[c] = ""
    out = out[USER_COLS].fillna("")
    is_gs, _ = ps.get_storage_status()
    if is_gs:
        ws = ps._open_named_worksheet("users", USER_COLS, default_rows=max(200, len(out) + 20))
        matrix = [USER_COLS] + [[str(r[c]) for c in USER_COLS] for _, r in out.iterrows()]
        ps._gsheet_retry(lambda: ws.clear())
        end_let = ps._col_letter(len(USER_COLS))
        ps._gsheet_retry(lambda: ws.update(range_name=f"A1:{end_let}{len(matrix)}", values=matrix, value_input_option="RAW"))
    else:
        out.to_csv(USERS_FILE, index=False)
def create_customer_account(username, full_name, plain_password, plan_code="FREE", notes=""):
    u_clean = str(username or "").strip().lower()
    if len(u_clean) < 3 or " " in u_clean:
        return False, "یوزر نیم کم از کم 3 حروف کا اور بغیر اسپیس کے ہونا چاہیے۔"
    if len(str(plain_password or "")) < 4:
        return False, "پاس ورڈ کم از کم 4 حروف کا ہونا چاہیے۔"

    df = load_users()
    if not df.empty and (df["username"].astype(str).str.strip().str.lower() == u_clean).any():
        return False, f"یوزر نیم '{u_clean}' پہلے سے موجود ہے۔"

    p_code = str(plan_code or "FREE").strip().upper()
    rules = get_plan_rules(p_code)
    now_dt = datetime.now(timezone.utc)
    exp_dt = now_dt + timedelta(days=int(rules["duration_days"]))

    new_row = {
        "username": u_clean,
        "full_name": str(full_name or u_clean).strip(),
        "password_hash": _hash_password(plain_password),
        "plan": p_code,
        "status": "ACTIVE",
        "created_at": now_dt.isoformat(),
        "expires_at": exp_dt.isoformat(),
        "wallet_usdt": str(float(rules["virtual_capital"])),
        "notes": str(notes or "").strip(),
    }
    updated = pd.DataFrame([new_row]) if df.empty else pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
    _save_all_users(updated)
    return True, f"کسٹمر اکاؤنٹ '{u_clean}' ({rules['label']}) بن گیا اور ${rules['virtual_capital']:.0f} مشق بیلنس شامل کر دیا گیا۔"

def update_customer_plan_or_status(username, new_plan=None, new_status=None, reset_wallet=False):
    u_clean = str(username or "").strip().lower()
    df = load_users()
    if df.empty:
        return False, "کوئی کسٹمر اکاؤنٹ موجود نہیں۔"
    mask = df["username"].astype(str).str.strip().str.lower() == u_clean
    if not mask.any():
        return False, f"یوزر '{u_clean}' نہیں ملا۔"

    idx = df[mask].index[0]
    now_dt = datetime.now(timezone.utc)
    if new_plan:
        p_code = str(new_plan).strip().upper()
        rules = get_plan_rules(p_code)
        df.at[idx, "plan"] = p_code
        df.at[idx, "expires_at"] = (now_dt + timedelta(days=int(rules["duration_days"]))).isoformat()
        if reset_wallet:
            df.at[idx, "wallet_usdt"] = str(float(rules["virtual_capital"]))
    elif reset_wallet:
        cur_p = str(df.at[idx, "plan"] or "FREE").strip().upper()
        rules = get_plan_rules(cur_p)
        df.at[idx, "wallet_usdt"] = str(float(rules["virtual_capital"]))

    if new_status:
        df.at[idx, "status"] = str(new_status).strip().upper()

    _save_all_users(df)
    return True, f"کسٹمر '{u_clean}' کا ریکارڈ اپ ڈیٹ ہو گیا۔"

def authenticate_customer(username, plain_password):
    u_clean = str(username or "").strip().lower()
    if not u_clean or not plain_password:
        return False, "Please enter username and password.", None

    df = load_users()
    if df.empty:
        return False, "Invalid username or password.", None

    mask = df["username"].astype(str).str.strip().str.lower() == u_clean
    if not mask.any():
        return False, "Invalid username or password.", None

    row = df[mask].iloc[0].to_dict()
    if not _verify_password(plain_password, row.get("password_hash", "")):
        return False, "Invalid username or password.", None

    st_val = str(row.get("status", "ACTIVE")).strip().upper()
    if st_val != "ACTIVE":
        return False, "Your account is currently suspended. Contact Academy Support.", None

    exp_str = str(row.get("expires_at", "")).strip()
    days_left = 0
    if exp_str:
        try:
            exp_dt = datetime.fromisoformat(exp_str)
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            now_dt = datetime.now(timezone.utc)
            if now_dt > exp_dt:
                return False, f"Your plan ({row.get('plan', 'FREE')}) has expired. Contact support to renew.", None
            days_left = max(0, (exp_dt - now_dt).days)
        except Exception:
            pass

    row["days_left"] = days_left
    row["plan_rules"] = get_plan_rules(row.get("plan", "FREE"))
    return True, "Login successful!", row

def change_customer_password(username, old_password, new_password):
    u_clean = str(username or "").strip().lower()
    if len(str(new_password or "")) < 4:
        return False, "New password must be at least 4 characters long."
    df = load_users()
    if df.empty:
        return False, "Account not found."
    mask = df["username"].astype(str).str.strip().str.lower() == u_clean
    if not mask.any():
        return False, "Account not found."
    idx = df[mask].index[0]
    if not _verify_password(old_password, df.at[idx, "password_hash"]):
        return False, "Current password is incorrect."
    df.at[idx, "password_hash"] = _hash_password(new_password)
    _save_all_users(df)
    return True, "Password updated successfully."
