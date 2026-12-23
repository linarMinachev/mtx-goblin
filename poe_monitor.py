
import json
import re
import html
import logging
import urllib.request

from datetime import datetime, timezone, timedelta


GAMES = {
    238960: "🟠 PATH OF EXILE 1",
    2694490: "🔵 PATH OF EXILE 2",
}

API = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"


def fetch_news(app_id):
    url = f"{API}?appid={app_id}&count=100&maxlength=0"

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "MTX-Goblin/1.0"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))

    return data.get("appnews", {}).get("newsitems", [])


def bbcode_to_text(content):
    text = html.unescape(content or "")

    # Удаляем картинки из текста: изображения наград
    # пока не прикрепляем, чтобы не показывать случайные арты.
    text = re.sub(
        r"\[img\].*?\[/img\]",
        " ",
        text,
        flags=re.I | re.S
    )

    text = re.sub(
        r"\[url=[^\]]*\](.*?)\[/url\]",
        r"\1",
        text,
        flags=re.I | re.S
    )

    text = re.sub(
        r"\[/?(?:h[1-6]|p|div|br|li|list|ul|ol)\b[^\]]*\]",
        "\n",
        text,
        flags=re.I
    )

    text = re.sub(r"\[\*\]", "\n", text)

    text = re.sub(
        r"\[/?(?:b|i|u|strike|quote|center|list)\b[^\]]*\]",
        "",
        text,
        flags=re.I
    )

    text = re.sub(r"<[^>]+>", " ", text)

    text = re.sub(
        r"\[/?[a-zA-Z0-9_]+[^\]]*\]",
        " ",
        text
    )

    lines = []

    for line in text.splitlines():
        line = re.sub(r"\s+", " ", line).strip()

        if line:
            lines.append(line)

    return "\n".join(lines)


def parse_date(value, published):
    value = re.sub(
        r"(\d+)(st|nd|rd|th)",
        r"\1",
        value,
        flags=re.I
    )

    match = re.search(
        r"\b(PDT|PST|UTC)\b",
        value,
        re.I
    )

    if not match:
        return None

    zones = {
        "PDT": timezone(timedelta(hours=-7)),
        "PST": timezone(timedelta(hours=-8)),
        "UTC": timezone.utc,
    }

    zone = zones[match.group(1).upper()]

    value = re.sub(
        r"\b(PDT|PST|UTC)\b",
        "",
        value,
        flags=re.I
    )

    value = value.replace(",", " ")
    value = re.sub(r"\s+", " ", value).strip()

    formats = [
        "%I%p %b %d",
        "%I %p %b %d",
        "%I:%M%p %b %d",
        "%I:%M %p %b %d",
        "%I%p %B %d",
        "%I %p %B %d",
        "%I:%M%p %B %d",
        "%I:%M %p %B %d",
        "%b %d %I%p",
        "%b %d %I %p",
        "%B %d %I%p",
        "%B %d %I %p",
        "%b %d %Y %I:%M %p",
        "%B %d %Y %I:%M %p",
    ]

    for fmt in formats:
        try:
            result = datetime.strptime(value, fmt)

            if "%Y" not in fmt:
                result = result.replace(year=published.year)

            result = result.replace(
                tzinfo=zone
            ).astimezone(timezone.utc)

            if (
                "%Y" not in fmt
                and result < published - timedelta(days=180)
            ):
                result = result.replace(
                    year=published.year + 1
                )

            return result

        except ValueError:
            continue

    return None


def get_dates(text, published):
    start_match = re.search(
        r"Start Time:\s*([^\n]+)",
        text,
        re.I
    )

    end_match = re.search(
        r"End Time:\s*([^\n]+)",
        text,
        re.I
    )

    if start_match and end_match:
        start = parse_date(
            start_match.group(1),
            published
        )

        end = parse_date(
            end_match.group(1),
            published
        )

        return start, end

    # Альтернативный формат дат в Support a Streamer.
    match = re.search(
        r"from\s+(.+?)\s+to\s+(.+?)(?:\.|\n|$)",
        text,
        re.I
    )

    if match:
        return (
            parse_date(match.group(1), published),
            parse_date(match.group(2), published),
        )

    return None, None


def get_sections(text):
    lines = text.splitlines()

    sections = []
    current = None

    for line in lines:
        watch = re.search(
            r"(?:Week\s+\d+\s+)?Twitch Drops\s*[-–:]\s*(.+)",
            line,
            re.I
        )

        support = re.search(
            r"Support a Streamer",
            line,
            re.I
        )

        if watch:
            if current:
                sections.append(current)

            current = {
                "type": "watch",
                "reward": watch.group(1).strip(),
                "lines": [line],
            }

        elif support:
            if current:
                sections.append(current)

            current = {
                "type": "subscription",
                "reward": "",
                "lines": [line],
            }

        elif current:
            if re.match(
                r"^(FAQ|How to|Linking your)",
                line,
                re.I
            ):
                sections.append(current)
                current = None

            else:
                current["lines"].append(line)

    if current:
        sections.append(current)

    return sections


def get_reward(section):
    if section["type"] == "watch":
        return section["reward"].strip(" .:-")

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
            duration = match.group(1).strip()

            return (
                f"Посмотреть {duration} трансляций "
                f"в категории игры на Twitch."
            )

        return None

    match = re.search(
        r"(?:purchasing or gifting|purchase or gift)\s+"
        r"(\d+)\s+Twitch subscriptions?",
        text,
        re.I
    )

    if not match:
        return None

    count = match.group(1)

    condition = (
        f"Купить или подарить {count} платных "
        f"подписки Twitch."
    )

    if re.search(r"any tier", text, re.I):
        condition += " Подписки любого уровня."

    if re.search(r"Prime Subs? are excluded|Prime.*excluded", text, re.I):
        condition += " Prime не учитывается."

    return condition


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

    text = bbcode_to_text(content)

    published = datetime.fromtimestamp(
        item.get("date", 0),
        timezone.utc
    )

    now = datetime.now(timezone.utc)

    for section in get_sections(text):
        reward = get_reward(section)

        if not reward:
            continue

        section_text = "\n".join(section["lines"])

        start, end = get_dates(
            section_text,
            published
        )

        if not start or not end:
            logging.info(
                "Dates not verified: %s",
                reward
            )
            continue

        if now < start or now > end:
            logging.info(
                "Campaign inactive: %s",
                reward
            )
            continue

        condition = get_condition(section)

        if not condition:
            logging.info(
                "Condition not verified: %s",
                reward
            )
            continue

        if section["type"] == "watch":
            kind = "🎁 <b>БЕСПЛАТНЫЙ TWITCH DROP</b>"
        else:
            kind = "💎 <b>НАГРАДА ЗА ПОДПИСКИ</b>"

        safe_game = html.escape(game)
        safe_reward = html.escape(reward)
        safe_condition = html.escape(condition)
        safe_link = html.escape(link, quote=True)

        message = (
            f"<b>{safe_game}</b>\n\n"
            f"{kind}\n\n"
            f"📦 <b>{safe_reward}</b>\n\n"
            f"📅 <b>Начало:</b> {format_date(start)}\n"
            f"📅 <b>Конец:</b> {format_date(end)}\n\n"
            f"⏱ <b>Условия:</b>\n{safe_condition}\n\n"
            f'<a href="{safe_link}">Официальный анонс в Steam</a>'
        )

        process_drop(
            game,
            reward,
            link,
            message=message
        )


def check_for_drops(process_drop):
    logging.info(
        "MTX Goblin checking official Steam news"
    )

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

    logging.info(
        "MTX Goblin finished checking"
    )
