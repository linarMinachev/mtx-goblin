
import re
import json
import html
import logging
import urllib.request
import xml.etree.ElementTree as ET

from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin

RSS_URLS = [
    "https://www.pathofexile.com/news/rss",
    "https://www.pathofexile2.com/en/news/rss",
]

USER_AGENT = "Mozilla/5.0 (compatible; MTXGoblin/1.0)"

class ImageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "img":
            return

        attrs = dict(attrs)
        src = attrs.get("src") or attrs.get("data-src")

        if src:
            self.images.append(src)


def fetch(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace")


def clean_text(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def parse_date(value):
    value = value.strip()

    formats = [
        "%b %d, %Y, %I:%M %p",
        "%B %d, %Y, %I:%M %p",
        "%b %d, %Y",
        "%B %d, %Y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            pass

    return None


def get_campaign_dates(text):
    start_match = re.search(
        r"Start Time:\s*([^\n\r]+)",
        text,
        re.IGNORECASE
    )

    end_match = re.search(
        r"End Time:\s*([^\n\r]+)",
        text,
        re.IGNORECASE
    )

    if not start_match or not end_match:
        return None, None

    start = parse_date(start_match.group(1))
    end = parse_date(end_match.group(1))

    return start, end


def get_game(title, url, text):
    content = f"{title} {url} {text}".lower()

    if "pathofexile2.com" in url.lower() or re.search(
        r"path of exile 2|poe 2", content
    ):
        return "🔵 PATH OF EXILE 2"

    if "pathofexile.com" in url.lower() or re.search(
        r"path of exile 1|poe 1", content
    ):
        return "🟠 PATH OF EXILE 1"

    return None


def get_images(page_url, page):
    parser = ImageParser()
    parser.feed(page)

    result = []

    for src in parser.images:
        full_url = urljoin(page_url, src)

        if not full_url.startswith("https://"):
            continue

        lowered = full_url.lower()

        if any(word in lowered for word in [
            "logo", "avatar", "icon", "header"
        ]):
            continue

        if full_url not in result:
            result.append(full_url)

    return result


def extract_rewards(text):
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    rewards = []
    current = None

    for line in lines:
        if re.search(
            r"^(Week\s+\d+\s+)?Twitch Drops?\s*[-–:]",
            line,
            re.IGNORECASE
        ):
            if current:
                rewards.append(current)

            current = {
                "name": line.split("—")[-1].split("-")[-1].strip(),
                "condition": ""
            }
            continue

        if re.search(r"Support a Streamer", line, re.IGNORECASE):
            if current:
                rewards.append(current)
                current = None

            current = {
                "name": "Support a Streamer reward",
                "condition": "Платная награда за подписки"
            }
            continue

        if current and re.search(
            r"watch time|watching|subscriptions|subs",
            line,
            re.IGNORECASE
        ):
            current["condition"] += " " + line

    if current:
        rewards.append(current)

    return rewards


def check_for_drops(process_drop):
    now = datetime.now(timezone.utc)
    checked = set()

    for rss_url in RSS_URLS:
        try:
            root = ET.fromstring(fetch(rss_url))
        except Exception as error:
            logging.warning("RSS error %s: %s", rss_url, error)
            continue

        for item in root.findall(".//item"):
            title = clean_text(item.findtext("title", ""))
            link = item.findtext("link", "").strip()

            if not link or link in checked:
                continue

            checked.add(link)

            if not re.search(r"twitch\s*drops?", title, re.IGNORECASE):
                continue

            try:
                page = fetch(link)
            except Exception as error:
                logging.warning("Page error %s: %s", link, error)
                continue

            page_text = clean_text(page)
            game = get_game(title, link, page_text)

            if not game:
                continue

            start, end = get_campaign_dates(page_text)

            if not start or not end:
                logging.info("No reliable campaign dates: %s", title)
                continue

            if now < start or now > end:
                logging.info("Campaign not active: %s", title)
                continue

            rewards = extract_rewards(page_text)
            images = get_images(link, page)

            if not rewards:
                logging.info("No rewards parsed: %s", title)
                continue

            for index, reward in enumerate(rewards):
                image_url = images[index] if index < len(images) else None

                message = (
                    f"{game}\n\n"
                    f"🎁 НОВЫЙ TWITCH DROP!\n\n"
                    f"📦 {reward['name']}\n\n"
                    f"📅 Начало: {start.strftime('%d.%m.%Y %H:%M UTC')}\n"
                    f"📅 Конец: {end.strftime('%d.%m.%Y %H:%M UTC')}\n\n"
                    f"⏱ Условия: "
                    f"{reward['condition'] or 'Смотри официальный анонс'}\n\n"
                    f"🔗 {link}"
                )

                process_drop(
                    game,
                    reward["name"] + ":" + link,
                    link,
                    message=message,
                    image_url=image_url
                )
