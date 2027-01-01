import hashlib
import hmac
import struct
import time
from collections import defaultdict, deque

RATE_BUCKETS = defaultdict(deque)
DEVICE_REGISTRY = defaultdict(list)  # username -> list of device_fingerprints (max 2)

def check_rate_limit(client_key: str, max_requests: int = 30, window_sec: int = 60) -> bool:
    """Sliding-window rate limiter to prevent brute-force and scraping."""
    now = time.time()
    q = RATE_BUCKETS[client_key]
    while q and now - q[0] > window_sec:
        q.popleft()
    if len(q) >= max_requests:
        return False
    q.append(now)
    return True

def verify_webhook_signature(raw_body: bytes, signature_header: str, webhook_secret: str) -> bool:
    """Verifies HMAC-SHA256 payment webhook signature before activating any paid plan."""
    if not signature_header or not webhook_secret:
        return False
    expected = hmac.new(webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    clean_sig = signature_header.replace("sha256=", "").strip()
    return hmac.compare_digest(expected, clean_sig)

def verify_totp_2fa(secret_bytes: bytes, user_code: str, window: int = 1) -> bool:
    """RFC-6238 TOTP 2FA verification (6-digit authenticator code)."""
    if not user_code or not user_code.isdigit() or len(user_code) != 6:
        return False
    timestep = int(time.time() // 30)
    for offset in range(-window, window + 1):
        msg = struct.pack(">Q", timestep + offset)
        digest = hmac.new(secret_bytes, msg, hashlib.sha1).digest()
        pos = digest[-1] & 0x0F
        truncated = struct.unpack(">I", digest[pos:pos + 4])[0] & 0x7FFFFFFF
        code = f"{truncated % 1000000:06d}"
        if hmac.compare_digest(code, user_code):
            return True
    return False

def enforce_device_limit(username: str, device_fp: str, max_devices: int = 2) -> tuple:
    """Enforces maximum 2 registered devices per member account."""
    if not device_fp:
        return False, "Missing device fingerprint"
    devs = DEVICE_REGISTRY[username]
    if device_fp in devs:
        return True, "Authorized device"
    if len(devs) >= max_devices:
        return False, f"Device limit reached ({max_devices}/{max_devices}). Contact admin to reset."
    devs.append(device_fp)
    return True, "Device registered"

def verify_server_entitlement(user_row: dict, requested_tier: int, device_fp: str) -> dict:
    """Server-side entitlement check: status, expiry, plan level, and device lock."""
    if not user_row:
        return {"allowed": False, "reason": "Account not found"}
    if str(user_row.get("status", "")).upper() != "ACTIVE":
        return {"allowed": False, "reason": "Account inactive or suspended"}
    if float(user_row.get("expiry_epoch", 0)) < time.time():
        return {"allowed": False, "reason": "Subscription expired"}
    if int(user_row.get("tier_level", 0)) < requested_tier:
        return {"allowed": False, "reason": "Upgrade required for this tier"}
    ok_dev, dev_msg = enforce_device_limit(user_row["username"], device_fp)
    if not ok_dev:
        return {"allowed": False, "reason": dev_msg}
    return {"allowed": True, "reason": "Verified", "tier": int(user_row["tier_level"])}
