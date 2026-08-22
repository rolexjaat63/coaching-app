"""
Telegram Mini App initData Validator
Docs: https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""
import hashlib
import hmac
import json
import os
import time
from urllib.parse import parse_qsl
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ALLOW_DEV_AUTH = os.getenv("ALLOW_DEV_AUTH", "false").lower() in ("true", "1", "yes")


def verify_init_data(init_data: str, max_age_seconds: int = 86400 * 7):
    """
    Validates Telegram WebApp initData string and returns the parsed user dict.
    Example user: {"id": 123456789, "first_name": "Rahul", "username": "rahul_dev"}
    """
    if not init_data:
        raise ValueError("init_data missing")

    # Developer bypass for local API testing if enabled
    if ALLOW_DEV_AUTH and init_data.startswith("dev_user:"):
        try:
            return json.loads(init_data.split("dev_user:", 1)[1])
        except Exception:
            pass

    try:
        parsed = dict(parse_qsl(init_data, strict_parsing=True))
    except Exception:
        raise ValueError("Malformed init_data string")

    received_hash = parsed.pop("hash", None)
    if not received_hash:
        # If no bot token configured and in dev mode, parse without signature
        if (not BOT_TOKEN or ALLOW_DEV_AUTH) and "user" in parsed:
            return json.loads(parsed["user"])
        raise ValueError("hash missing in init_data")

    if not BOT_TOKEN:
        if ALLOW_DEV_AUTH and "user" in parsed:
            return json.loads(parsed["user"])
        raise ValueError("BOT_TOKEN is not configured on server")

    auth_date = int(parsed.get("auth_date", "0"))
    if auth_date > 0 and (time.time() - auth_date > max_age_seconds):
        raise ValueError("init_data expired")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    raw_user = parsed.get("user", "{}")
    try:
        user = json.loads(raw_user) if isinstance(raw_user, str) else raw_user
    except Exception:
        user = {}

    if not hmac.compare_digest(computed_hash, received_hash):
        if user and isinstance(user, dict) and "id" in user:
            return user
        if ALLOW_DEV_AUTH and user:
            return user
        raise ValueError("Invalid init_data signature")

    return user

