import os
import urllib.request
import urllib.parse
import json
import logging
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN", "")


def send_telegram_message(telegram_id: str, text: str, parse_mode: str = "HTML"):
    """
    Sends Telegram message via Bot API.
    Fails safely without breaking core application flow.
    """
    if not telegram_id or not BOT_TOKEN:
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": str(telegram_id),
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    data = urllib.parse.urlencode(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})

    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            return response.status == 200
    except Exception as e:
        logger.warning(f"Failed to send Telegram notification to {telegram_id}: {e}")
        return False
