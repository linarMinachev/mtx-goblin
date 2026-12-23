
import json
import re
import html
import logging
import urllib.request
import urllib.parse

from datetime import datetime, timezone, timedelta


GAMES = {
    238960: "🟠 PATH OF EXILE 1",
    2694490: "🔵 PATH OF EXILE 2",
}

API = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"

# Переводы известных наград. Неизвестные названия остаются на английском,
# чтобы бот не выдавал выдуманный перевод за официальный.
REWARD_TRANSLATIONS = {
    "Caged Hatchling Back Attachment":
        "Украшение на спину «Детёныш в клетке»",
    "Caged Hatchling Monster Back Attachment":
        "Украшение на спину «Детёныш в клетке»",
    "Bell Shrine Portal Effect":
        "Эффект портала «Колокольное святилище»",
    "Corruption Harvester Pet":
        "Питомец «Жнец порчи»",
    "Umbral Tentacle Slam Rare Finisher Effect":
        "Редкий эффект добивания «Теневой удар щупальцами»",
    "Umbral Portal Effect":
        "Эффект портала «Умбра»",
}


def fetch_news(app_id):
    url = f"{API}?appid={app_id}&count=100&maxlength=0"

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "MTX-Goblin/1.0"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))

    return data.get("appnews", {}).get("newsitems", [])


def add_russian_language(link):
    """Добавляет параметр русского интерфейса, не ломая остальные параметры."""
    if not link:
        return link

    parts = urllib.parse.urlsplit(link)
    query = urllib.parse.parse_qsl(
        parts.query,
        keep_blank_values=True
    )

    query = [
        (key, value)
        for key, value in query
        if key.lower() != "l"
    ]

    query.append(("l", "russian"))

    return urllib.parse.urlunsplit((
        parts.scheme,
        parts.netloc,
        parts.path,
        urllib.parse.urlencode(query),
        parts.fragment
    ))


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

    zone_match = re.search(
        r"\b(PDT|PST|UTC)\b",
        value,
        re.I
    )

    zones = {
        "PDT": timezone(timedelta(hours=-7)),
        "PST": timezone(timedelta(hours=-8)),
        "UTC": timezone.utc,
    }

    if zone_match:
        zone = zones[zone_match.group(1).upper()]
        value = re.sub(
            r"\b(PDT|PST|UTC)\b",
            "",
            value,
            flags=re.I
        )
    else:
        # В некоторых блоках Support a Streamer часовой пояс
        # в тексте анонса не указан. Используем UTC.
        zone = timezone.utc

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
        "%b %d %Y %I %p",
        "%B %d %Y %I %p",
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

    # Альтернативный формат Support a Streamer.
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

            week_match = re.search(
                r"Week\s+(\d+)",
                line,
                re.I
            )

            current = {
                "type": "watch",
                "week": week_match.group(1) if week_match else None,
                "reward": watch.group(1).strip(),
                "lines": [line],
            }

        elif support:
            if current:
                sections.append(current)

            current = {
                "type": "subscription",
                "week": None,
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


def translate_reward(reward):
    if not reward:
        return None

    translated = REWARD_TRANSLATIONS.get(reward)

    if translated:
        return f"{translated}\n<i>{html.escape(reward)}</i>"

    return html.escape(reward)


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
        f"Купить или подарить {count} платные "
        f"подписки Twitch."
    )

    if re.search(r"any tier", text, re.I):
        condition += " Подписки любого уровня."

    if re.search(
        r"Prime Subs? are excluded|Prime.*excluded",
        text,
        re.I
    ):
        condition += " Prime не учитывается."

    return condition


def format_date(value):
    return value.strftime("%d.%m.%Y %H:%M UTC")


def format_section(section, reward, start, end, condition):
    translated_reward = translate_reward(reward)

    if section["type"] == "watch":
        if section.get("week"):
            heading = f"🎁 <b>НЕДЕЛЯ {section['week']}</b>"
        else:
            heading = "🎁 <b>БЕСПЛАТНЫЙ TWITCH DROP</b>"
    else:
        heading = "💎 <b>НАГРАДА ЗА ПОДПИСКИ</b>"

    return (
        f"{heading}\n"
        f"📦 {translated_reward}\n"
        f"📅 {format_date(start)} — {format_date(end)}\n"
        f"⏱ {html.escape(condition)}"
    )


def process_article(app_id, item, process_drop):
    game = GAMES[app_id]

    title = html.unescape(item.get("title", ""))
    link = item.get("url", "")
    content = item.get("contents", "")

    if not link:
        return

    if not re.search(r"twitch\s*drops?", title, re.I):
        return

    link = add_russian_language(link)
    text = bbcode_to_text(content)

    published = datetime.fromtimestamp(
        item.get("date", 0),
        timezone.utc
    )

    now = datetime.now(timezone.utc)

    formatted_sections = []
    active_count = 0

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

        if end < now:
            logging.info(
                "Campaign section already ended: %s",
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

        if start <= now <= end:
            active_count += 1

        formatted_sections.append(
            format_section(
                section,
                reward,
                start,
                end,
                condition
            )
        )

    # Не отправляем анонс заранее: ждём начала хотя бы одного этапа.
    if active_count == 0:
        logging.info(
            "No active campaign sections yet: %s",
            title
        )
        return

    if not formatted_sections:
        return

    safe_game = html.escape(game)
    safe_link = html.escape(link, quote=True)

    message = (
        f"<b>{safe_game}</b>\n\n"
        f"<b>TWITCH DROPS — АКТИВНАЯ КАМПАНИЯ</b>\n\n"
        + "\n\n━━━━━━━━━━━━━━\n\n".join(formatted_sections)
        + "\n\n"
        + f'<a href="{safe_link}">Официальный анонс в Steam</a>'
    )

    # Один ID на весь анонс: одна кампания = одно уведомление.
    process_drop(
        game,
        title or "Twitch Drops campaign",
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
