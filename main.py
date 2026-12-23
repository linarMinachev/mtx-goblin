
import os
import json
import html
import logging
import urllib.request
import urllib.parse
import uuid

from datetime import datetime, timezone
from poe_monitor import check_for_drops


BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

STATE_FILE = "data/sent_drops.json"
API_URL = f"https://api.telegram.org/bot{BOT_TOKEN}/"

GAME_LOGOS = {
    "🟠 PATH OF EXILE 1": "assets/1poe.jpg",
    "🔵 PATH OF EXILE 2": "assets/2poe.jpg",
}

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
        "parse_mode": "HTML",
        "disable_web_page_preview": "true"
    })


def send_photo(image_path, caption):
    boundary = "----MTXGoblin" + uuid.uuid4().hex

    with open(image_path, "rb") as image_file:
        image_data = image_file.read()

    filename = os.path.basename(image_path)

    parts = []

    def add_field(name, value):
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode("utf-8")
        )

    add_field("chat_id", CHAT_ID)
    add_field("caption", caption[:1024])
    add_field("parse_mode", "HTML")

    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="photo"; filename="{filename}"\r\n'
        f"Content-Type: image/jpeg\r\n\r\n".encode("utf-8")
        + image_data
        + b"\r\n"
    )

    parts.append(f"--{boundary}--\r\n".encode("utf-8"))

    body = b"".join(parts)

    request = urllib.request.Request(
        API_URL + "sendPhoto",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}"
        }
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        result = json.loads(response.read().decode("utf-8"))

    if not result.get("ok"):
        raise RuntimeError(f"Telegram error: {result}")

    return result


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


def send_game_message(game, message):
    image_path = GAME_LOGOS.get(game)

    if image_path and os.path.isfile(image_path):
        try:
            send_photo(image_path, message)
            logging.info("Image notification sent: %s", game)
            return

        except Exception as error:
            logging.warning("Image sending failed: %s", error)

    else:
        logging.warning("Image not found: %s", image_path)

    send_telegram(message)


def process_drop(game, title, url, message=None, image_url=None):
    state = load_state()

    drop_id = f"{game}:{title}:{url}"

    if drop_id in state["sent"]:
        logging.info("Already notified: %s", title)
        return

    if message is None:
        safe_game = html.escape(game)
        safe_title = html.escape(title)
        safe_url = html.escape(url, quote=True)

        message = (
            f"<b>{safe_game}</b>\n\n"
            f"🎁 <b>Новый Twitch Drop</b>\n\n"
            f"📦 {safe_title}\n\n"
            f'<a href="{safe_url}">Официальный анонс в Steam</a>'
        )

    send_game_message(game, message)

    state["sent"].append(drop_id)
    save_state(state)

    logging.info("Notification sent: %s", title)


def main():
    logging.info("MTX Goblin awakened!")

    test_mode = os.environ.get("TEST_MODE", "").lower() in (
        "1", "true", "yes"
    )

    if test_mode:
        tests = [
            (
                "🟠 PATH OF EXILE 1",
                "Тестовая награда PoE 1",
                "🎁 <b>БЕСПЛАТНЫЙ DROP</b>\n\n"
                "📦 Тестовая награда PoE 1\n\n"
                "📅 <b>Начало:</b> 23.12.2026 10:00 UTC\n"
                "📅 <b>Конец:</b> 26.12.2026 10:00 UTC\n\n"
                "⏱ <b>Условие:</b> 3 часа просмотра трансляций.\n\n"
                '<a href="https://store.steampowered.com/app/238960/?l=russian">'
                "Официальный анонс в Steam</a>"
            ),
            (
                "🔵 PATH OF EXILE 2",
                "Тестовая награда PoE 2",
                "💎 <b>НАГРАДА ЗА ПОДПИСКИ</b>\n\n"
                "📦 Тестовая награда PoE 2\n\n"
                "📅 <b>Начало:</b> 23.12.2026 10:00 UTC\n"
                "📅 <b>Конец:</b> 26.12.2026 10:00 UTC\n\n"
                "💎 <b>Условие:</b> 2 платные подписки Twitch. Prime не учитывается.\n\n"
                '<a href="https://store.steampowered.com/app/2694490/?l=russian">'
                "Официальный анонс в Steam</a>"
            )
        ]

        for game, title, message in tests:
            try:
                send_game_message(game, message)
            except Exception:
                logging.exception("Test message failed: %s", title)

        logging.info("Test messages sent.")
        return

    logging.info(
        "Current UTC time: %s",
        datetime.now(timezone.utc)
    )

    check_for_drops(process_drop)

    logging.info("MTX Goblin finished checking.")


if __name__ == "__main__":
    main()
