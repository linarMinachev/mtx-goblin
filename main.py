
import os
import json
import logging
import urllib.request
import urllib.parse

from datetime import datetime, timezone
from poe_monitor import check_for_drops


BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

STATE_FILE = "data/sent_drops.json"

API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}/"


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)


def telegram_request(method, data):
    encoded = urllib.parse.urlencode(data).encode("utf-8")

    request = urllib.request.Request(
        API_URL + method,
        data=encoded
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))

    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result}")

    return result


def send_telegram(message):
    telegram_request("sendMessage", {
        "chat_id": CHAT_ID,
        "text": message,
        "disable_web_page_preview": "true"
    })


def send_photo(image_url, caption):
    telegram_request("sendPhoto", {
        "chat_id": CHAT_ID,
        "photo": image_url,
        "caption": caption[:1024]
    })


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            state = json.load(file)

        if "sent" not in state:
            state["sent"] = []

        return state

    except FileNotFoundError:
        return {"sent": []}


def save_state(state):
    os.makedirs("data", exist_ok=True)

    temporary_file = STATE_FILE + ".tmp"

    with open(temporary_file, "w", encoding="utf-8") as file:
        json.dump(
            state,
            file,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temporary_file, STATE_FILE)


def process_drop(game, title, url, message=None, image_url=None):
    state = load_state()

    drop_id = f"{game}:{title}:{url}"

    if drop_id in state["sent"]:
        logging.info("Already notified: %s", title)
        return

    if message is None:
        message = (
            f"🎁 NEW TWITCH DROP!\n\n"
            f"{game}\n\n"
            f"📦 {title}\n\n"
            f"🔗 {url}"
        )

    if image_url:
        try:
            send_photo(image_url, message)
            logging.info("Photo notification sent: %s", title)

        except Exception as error:
            logging.warning(
                "Photo failed, sending text instead: %s",
                error
            )
            send_telegram(message)

    else:
        send_telegram(message)

    state["sent"].append(drop_id)
    save_state(state)

    logging.info("Notification sent: %s", title)


def main():
    logging.info("MTX Goblin awakened!")

    # Тестовый режим: отправляет пример сообщения
    # и не запускает проверку настоящих кампаний.
    if os.environ.get("TEST_MODE") == "1":
        test_message = (
            "🟠 PATH OF EXILE 1\n"
            "━━━━━━━━━━━━━━\n\n"
            "🎁 БЕСПЛАТНЫЙ DROP\n\n"
            "📦 ТЕСТОВАЯ НАГРАДА\n\n"
            "📅 Начало: 23.12.2026 10:00 UTC\n"
            "📅 Конец: 26.12.2026 10:00 UTC\n\n"
            "⏱ Условия:\n"
            "Нужно посмотреть 3 часа трансляций.\n\n"
            "🔗 Это тестовое сообщение MTX Goblin."
        )

        send_telegram(test_message)
        logging.info("Test message sent.")
        return

    logging.info(
        "Current UTC time: %s",
        datetime.now(timezone.utc)
    )

    check_for_drops(process_drop)

    logging.info("MTX Goblin finished checking.")


if __name__ == "__main__":
    main()
