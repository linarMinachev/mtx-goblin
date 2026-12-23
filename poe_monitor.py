
import json
import re
import html
import logging
import urllib.request

from html.parser import HTMLParser
from datetime import datetime, timezone, timedelta
from urllib.parse import quote

# Официальные Steam App ID
GAMES = {
    238960: "🟠 PATH OF EXILE 1",
    2694490: "🔵 PATH OF EXILE 2",
}

API = (
    "https://api.steampowered.com/"
    "ISteamNews/GetNewsForApp/v2/"
)


class ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.images = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag in ("p", "div", "br", "h1", "h2", "h3", "li"):
            self.text.append("\n")

        if tag == "img":
            self.images.append({
                "src": attrs.get("src", ""),
                "alt": attrs.get("alt", ""),
                "title": attrs.get("title", ""),
            })

    def handle_data(self, data):
        self.text.append(data)

    def get_text(self):
    value = html.unescape(" ".join(self.text))

    # Превращаем BBCode-разметку Steam в отдельные строки
    value = re.sub(
        r"\[/?(?:h[1-6]|p|div|br|li|list|ul|ol)\b[^\]]*\]",
        "\n",
        value,
        flags=re.I
    )

    # Убираем форматирование
    value = re.sub(
        r"\[/?(?:b|i|u|strike|url|quote|center)\b[^\]]*\]",
        "",
        value,
        flags=re.I
    )

    # Убираем HTML-разметку
    value = re.sub(r"<[^>]+>", " ", value)

    # Чистим пробелы, сохраняя разделение строк
    lines = [
        re.sub(r"\s+", " ", line).strip()
        for line in value.splitlines()
    ]

    return "\n".join(line for line in lines if line)


def fetch_news(app_id):
    url = (
        f"{API}?appid={app_id}"
        "&count=100&maxlength=0"
    )

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "MTX-Goblin/1.0"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))

    return data.get("appnews", {}).get("newsitems", [])


def parse_date(value, published):
    value = value.strip()
    value = re.sub(
        r"(\d+)(st|nd|rd|th)",
        r"\1",
        value,
        flags=re.I
    )

    match = re.search(r"\b(PDT|PST|UTC)\b", value, re.I)

    if not match:
        return None

    zone_name = match.group(1).upper()

    zones = {
        "PDT": timezone(timedelta(hours=-7)),
        "PST": timezone(timedelta(hours=-8)),
        "UTC": timezone.utc,
    }

    zone = zones[zone_name]
    value = re.sub(r"\b(PDT|PST|UTC)\b", "", value, flags=re.I)
    value = value.replace(",", " ")
    value = re.sub(r"\s+", " ", value).strip()

    formats = [
        "%I%p %b %d",
        "%I %p %b %d",
        "%I%p %B %d",
        "%I %p %B %d",
        "%b %d %I%p",
        "%b %d %I %p",
        "%B %d %I%p",
        "%B %d %I %p",
        "%B %d %Y %I:%M %p",
        "%b %d %Y %I:%M %p",
    ]

    for fmt in formats:
        try:
            result = datetime.strptime(value, fmt)

            if "%Y" not in fmt:
                result = result.replace(year=published.year)

            return result.replace(
                tzinfo=zone
            ).astimezone(timezone.utc)

        except ValueError:
            continue

    return None


def get_dates(text, published):
    start_match = re.search(
        r"Start Time\s*:\s*([^\n]+)",
        text,
        re.I
    )

    end_match = re.search(
        r"End Time\s*:\s*([^\n]+)",
        text,
        re.I
    )

    if not start_match or not end_match:
        return None, None

    start = parse_date(start_match.group(1), published)
    end = parse_date(end_match.group(1), published)

    return start, end


def normalize(value):
    return re.sub(
        r"[^a-z0-9]+",
        " ",
        value.lower()
    ).strip()


def find_reward_image(reward, images):
    reward_words = {
        word for word in normalize(reward).split()
        if len(word) >= 4
    }

    if not reward_words:
        return None

    for image in images:
        description = normalize(
            image.get("alt", "") + " " +
            image.get("title", "") + " " +
            image.get("src", "").split("/")[-1]
        )

        image_words = set(description.split())

        # Требуем совпадения всех значимых слов названия.
        if reward_words.issubset(image_words):
            src = image.get("src", "")

            if src.startswith("https://"):
                return src

    return None


def get_sections(text):
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    sections = []
    current = None

    for line in lines:
        match = re.match(
            r"(?:Week\s+\d+\s+)?Twitch Drops\s*[-–:]\s*(.+)",
            line,
            re.I
        )

        support = re.search(
            r"Support a Streamer",
            line,
            re.I
        )

        if match:
            if current:
                sections.append(current)

            current = {
                "type": "watch",
                "reward": match.group(1).strip(),
                "lines": [line]
            }

        elif support:
            if current:
                sections.append(current)

            current = {
                "type": "subscription",
                "reward": "",
                "lines": [line]
            }

        elif current:
            if re.match(r"^(FAQ|How to|Linking your)", line, re.I):
                sections.append(current)
                current = None
            else:
                current["lines"].append(line)

    if current:
        sections.append(current)

    return sections


def get_reward(section):
    if section["type"] == "watch":
        return section["reward"]

    text = " ".join(section["lines"])

    match = re.search(
        r"offering the (.+?) for purchasing",
        text,
        re.I
    )

    if match:
        return match.group(1).strip()

    return None


def get_condition(section):
    text = " ".join(section["lines"])

    if section["type"] == "watch":
        match = re.search(
            r"after\s+(.+?)\s+of accumulated watch time",
            text,
            re.I
        )

        if match:
            return (
                f"Смотреть трансляции в категории игры "
                f"{match.group(1).strip()}."
            )

        return None

    match = re.search(
        r"(purchasing or gifting .+?)(?:\.|$)",
        text,
        re.I
    )

    if match:
        return "Платная награда: " + match.group(1).strip() + "."

    return None


def format_date(value):
    return value.strftime("%d.%m.%Y %H:%M UTC")


def process_article(app_id, item, process_drop):
    game = GAMES[app_id]

    title = html.unescape(item.get("title", ""))
    link = item.get("url", "")
    content = item.get("contents", "")

    if not link:
        return

    if not re.search(r"twitch\s*drops?", title, re.I):
        return

    parser = ArticleParser()
    parser.feed(content)

    text = parser.get_text()
    images = parser.images

    published = datetime.fromtimestamp(
        item.get("date", 0),
        timezone.utc
    )

    sections = get_sections(text)
    now = datetime.now(timezone.utc)

    for section in sections:
        reward = get_reward(section)

        if not reward:
            continue

        start, end = get_dates(
            "\n".join(section["lines"]),
            published
        )

        if not start or not end:
            logging.info("Dates not verified: %s", reward)
            continue

        if now < start or now > end:
            logging.info("Campaign inactive: %s", reward)
            continue

        condition = get_condition(section)

        if not condition:
            logging.info("Condition not verified: %s", reward)
            continue

        image_url = find_reward_image(reward, images)

        kind = (
            "🎁 БЕСПЛАТНЫЙ DROP"
            if section["type"] == "watch"
            else "💎 НАГРАДА ЗА ПОДПИСКИ"
        )

        message = (
            f"{game}\n"
            f"━━━━━━━━━━━━━━\n\n"
            f"{kind}\n\n"
            f"📦 {reward}\n\n"
            f"📅 Начало: {format_date(start)}\n"
            f"📅 Конец: {format_date(end)}\n\n"
            f"⏱ Условия:\n{condition}\n\n"
            f"🔗 Официальный анонс:\n{link}"
        )

        process_drop(
            game,
            reward,
            link,
            message=message,
            image_url=image_url
        )


def check_for_drops(process_drop):
    logging.info("MTX Goblin checking official Steam news")

    for app_id in GAMES:
        try:
            news = fetch_news(app_id)

            for item in news:
                try:
                    process_article(
                        app_id,
                        item,
                        process_drop
                    )
                except Exception:
                    logging.exception(
                        "Article processing failed: %s",
                        item.get("title", "unknown")
                    )

        except Exception:
            logging.exception(
                "News fetch failed for app %s",
                app_id
            )

    logging.info("MTX Goblin finished checking")
