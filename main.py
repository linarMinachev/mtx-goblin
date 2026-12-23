
import os
import json
import logging
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from poe_monitor import check_for_drops

# =====================================
# MTX GOBLIN - CONFIGURATION
# =====================================

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

STATE_FILE = "data/sent_drops.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

# =====================================
# TELEGRAM
# =====================================

def send_telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    data = urllib.parse.urlencode({
        "chat_id": CHAT_ID,
        "text": message,
        "disable_web_page_preview": True
    }).encode()

    request = urllib.request.Request(url, data=data)

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode())

    if not result.get("ok"):
        raise RuntimeError("Telegram message failed")

    logging.info("Telegram notification sent")


# =====================================
# STATE STORAGE
# =====================================

def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return {"sent": []}


def save_state(state):
    os.makedirs("data", exist_ok=True)

    with open(STATE_FILE, "w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False, indent=2)


# =====================================
# DROP PROCESSING
# =====================================

def process_drop(game, title, url):
    state = load_state()

    drop_id = f"{game}:{url}"

    if drop_id in state["sent"]:
        logging.info("Already notified: %s", title)
        return

    message = (
        f"🎁 NEW TWITCH DROP!\n\n"
        f"{game}\n\n"
        f"📦 {title}\n\n"
        f"🔗 {url}"
    )

    send_telegram(message)

    state["sent"].append(drop_id)
    save_state(state)


# =====================================
# MAIN
# =====================================

def main():
    logging.info("MTX Goblin awakened!")

    logging.info("PoE 1 monitor ready")
    logging.info("PoE 2 monitor ready")

    logging.info("Current UTC time: %s", datetime.now(timezone.utc))

    check_for_drops(process_drop)

    logging.info("MTX Goblin finished checking.")


if __name__ == "__main__":
    main()
