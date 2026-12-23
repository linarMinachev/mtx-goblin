
import json
import re
import html
import logging
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET

from html.parser import HTMLParser
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime


GAMES = {
    238960: "🟠 PATH OF EXILE 1",
    2694490: "🔵 PATH OF EXILE 2",
}

STEAM_API = (
    "https://api.steampowered.com/"
    "ISteamNews/GetNewsForApp/v2/"
)

OFFICIAL_RSS = "https://www.pathofexile.com/news/rss"

# Подтверждённые русские публикации конкретных кампаний.
KNOWN_RUSSIAN_LINKS = {
    "poe1_umbra":
        "https://ru.pathofexile.com/forum/view-thread/4014068",

    "poe2_full_release":
        "https://www.pathofexile2.com/ru/community/post/995",
}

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


class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip_depth += 1

        if tag in (
            "p", "br", "div", "li", "h1", "h2",
            "h3", "h4", "tr"
        ):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip_depth = max(0, self.skip_depth - 1)

        if tag in (
            "p", "div", "li", "h1", "h2",
            "h3", "h4", "tr"
        ):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(data)

    def get_text(self):
        text = " ".join(self.parts)
        text = html.unescape(text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r" *\n *", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def fetch_url(url, timeout=30):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "MTX-Goblin/2.0",
            "Accept": "text/html,application/rss+xml,application/xml"
        }
    )

    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_news(app_id):
    url = (
        f"{STEAM_API}?appid={app_id}"
        "&count=100&maxlength=0"
    )

    data = json.loads(fetch_url(url).decode("utf-8"))

    return data.get("appnews", {}).get("newsitems", [])


def fetch_official_rss():
    try:
        raw = fetch_url(OFFICIAL_RSS)
        root = ET.fromstring(raw)

        items = []

        for element in root.iter():
            if element.tag.split("}")[-1].lower() != "item":
                continue

            item = {}

            for child in element:
                key = child.tag.split("}")[-1].lower()
                item[key] = child.text or ""

            title = item.get("title", "").strip()
            link = item.get("link", "").strip()

            if not title or not link:
                continue

            if not re.search(r"twitch\s*drops?", title, re.I):
                continue

            items.append(item)

        logging.info(
            "Official GGG RSS: found %s Twitch Drops articles",
            len(items)
        )

        return items

    except Exception:
        logging.exception("Official GGG RSS fetch failed")
        return []


def get_published(value):
    if not value:
        return datetime.now(timezone.utc)

    try:
        result = parsedate_to_datetime(value)

        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)

        return result.astimezone(timezone.utc)

    except Exception:
        return datetime.now(timezone.utc)


def get_official_article_text(url):
    try:
        raw = fetch_url(url, timeout=40)
        source = raw.decode("utf-8", errors="replace")

        parser = TextExtractor()
        parser.feed(source)

        return parser.get_text()

    except Exception:
        logging.exception(
            "Could not read official GGG article: %s",
            url
        )
        return ""


def get_app_id(title, url=""):
    value = f"{title} {url}".lower()

    if "pathofexile2.com" in value:
        return 2694490

    if "pathofexile.com" in value:
        return 238960

    return None


def normalize_official_link(url, app_id, title):
    if not url:
        return ""

    lowered = title.lower()
    parsed = urllib.parse.urlsplit(url)

    # Известная русская публикация PoE 1.
    if (
        app_id == 238960
        and "covens of umbra" in lowered
        and "twitch" in lowered
        and "drop" in lowered
    ):
        return KNOWN_RUSSIAN_LINKS["poe1_umbra"]

    # Известная русская публикация PoE 2.
    if (
        app_id == 2694490
        and "full release" in lowered
        and "twitch" in lowered
        and "drop" in lowered
    ):
        return KNOWN_RUSSIAN_LINKS["poe2_full_release"]

    host = parsed.netloc.lower()
    path = parsed.path

    # Форум Path of Exile: используем русское зеркало
    # только для адресов, которые действительно являются форумными.
    if (
        app_id == 238960
        and "pathofexile.com" in host
        and "/forum/view-thread/" in path
    ):
        return urllib.parse.urlunsplit((
            "https",
            "ru.pathofexile.com",
            path,
            parsed.query,
            parsed.fragment
        ))

    # Страницы сообщества PoE 2 имеют языковой маршрут /ru/.
    if (
        app_id == 2694490
        and "pathofexile2.com" in host
        and "/community/post/" in path
    ):
        return urllib.parse.urlunsplit((
            "https",
            "www.pathofexile2.com",
            "/ru" + path,
            parsed.query,
            parsed.fragment
        ))

    # Если русская версия не подтверждена, сохраняем
    # исходную официальную ссылку.
    return url


def bbcode_to_text(content):
    text = html.unescape(content or "")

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


def parse_date(value, published, default_zone):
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

    zones = {
        "PDT": timezone(timedelta(hours=-7)),
        "PST": timezone(timedelta(hours=-8)),
        "UTC": timezone.utc,
    }

    zone = (
        zones[match.group(1).upper()]
        if match
        else default_zone
    )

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


def get_dates(text, published, default_zone):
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
        return (
            parse_date(
                start_match.group(1),
                published,
                default_zone
            ),
            parse_date(
                end_match.group(1),
                published,
                default_zone
            )
        )

    match = re.search(
        r"from\s+(.+?)\s+to\s+(.+?)(?:\.|\n|$)",
        text,
        re.I
    )

    if match:
        return (
            parse_date(
                match.group(1),
                published,
                default_zone
            ),
            parse_date(
                match.group(2),
                published,
                default_zone
            )
        )

    return None, None


def get_sections(text):
    sections = []
    current = None

    for line in text.splitlines():
        watch = re.search(
            r"(?:Week\s+(\d+)\s+)?Twitch Drops\s*[-–:]\s*(.+)",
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
                "week": watch.group(1),
                "reward": watch.group(2).strip(),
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

    patterns = [
        r"offering the (.+?) for purchasing",
        r"offering (.+?) for purchasing",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.I)

        if match:
            return match.group(1).strip()

    return None


def translate_reward(reward):
    translated = REWARD_TRANSLATIONS.get(reward)

    if translated:
        return (
            f"{html.escape(translated)}\n"
            f"<i>{html.escape(reward)}</i>"
        )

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
    if section["type"] == "watch":
        if section.get("week"):
            heading = f"🎁 <b>НЕДЕЛЯ {section['week']}</b>"
        else:
            heading = "🎁 <b>БЕСПЛАТНЫЙ TWITCH DROP</b>"
    else:
        heading = "💎 <b>НАГРАДА ЗА ПОДПИСКИ</b>"

    return (
        f"{heading}\n"
        f"📦 {translate_reward(reward)}\n"
        f"📅 {format_date(start)} — {format_date(end)}\n"
        f"⏱ {html.escape(condition)}"
    )


def make_default_zone(text):
    if re.search(r"\bPDT\b", text, re.I):
        return timezone(timedelta(hours=-7))

    if re.search(r"\bPST\b", text, re.I):
        return timezone(timedelta(hours=-8))

    # В анонсах GGG без обозначения зоны не угадываем
    # PST/PDT: используем UTC как безопасное значение.
    return timezone.utc


def process_content(
    app_id,
    title,
    link,
    content,
    published,
    process_drop,
    processed_campaigns
):
    game = GAMES[app_id]

    if not re.search(r"twitch\s*drops?", title, re.I):
        return

    text = bbcode_to_text(content)
    default_zone = make_default_zone(text)

    now = datetime.now(timezone.utc)

    formatted_sections = []
    campaign_rewards = []
    active_count = 0

    for section in get_sections(text):
        reward = get_reward(section)

        if not reward:
            continue

        section_text = "\n".join(section["lines"])

        start, end = get_dates(
            section_text,
            published,
            default_zone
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

        campaign_rewards.append(reward)

        formatted_sections.append(
            format_section(
                section,
                reward,
                start,
                end,
                condition
            )
        )

    if not formatted_sections or active_count == 0:
        return

    # Один и тот же анонс, найденный в RSS и Steam,
    # не должен породить два сообщения за один запуск.
    campaign_key = (
        str(app_id)
        + ":"
        + "|".join(sorted(campaign_rewards))
    )

    if campaign_key in processed_campaigns:
        return

    processed_campaigns.add(campaign_key)

    safe_game = html.escape(game)
    safe_link = html.escape(link, quote=True)

    message = (
        f"<b>{safe_game}</b>\n\n"
        f"<b>TWITCH DROPS — АКТИВНАЯ КАМПАНИЯ</b>\n\n"
        + "\n\n━━━━━━━━━━━━━━\n\n".join(formatted_sections)
        + "\n\n"
        + f'<a href="{safe_link}">Официальный анонс GGG</a>'
    )

    # Название кампании строится по наградам,
    # а не по заголовку источника.
    campaign_title = " | ".join(sorted(campaign_rewards))

    process_drop(
        game,
        campaign_title,
        link,
        message=message
    )

    logging.info(
        "Campaign processed: %s / %s",
        game,
        campaign_title
    )


def process_official_rss(process_drop, processed_campaigns):
    items = fetch_official_rss()

    for item in items:
        title = html.unescape(item.get("title", "")).strip()
        url = item.get("link", "").strip()

        app_id = get_app_id(title, url)

        if app_id is None:
            # Общая RSS-лента Path of Exile может не указывать
            # игру в URL. Определяем её по заголовку.
            lowered = title.lower()

            if "path of exile 2" in lowered:
                app_id = 2694490
            elif "path of exile 1" in lowered:
                app_id = 238960
            else:
                app_id = 238960

        published = get_published(item.get("pubdate"))

        content = (
            item.get("encoded", "")
            or item.get("description", "")
            or item.get("content", "")
        )

        # RSS часто содержит только краткое описание.
        # Загружаем полную официальную страницу.
        page_text = get_official_article_text(url)

        if len(page_text) > len(bbcode_to_text(content)):
            content = page_text

        final_link = normalize_official_link(
            url,
            app_id,
            title
        )

        process_content(
            app_id,
            title,
            final_link,
            content,
            published,
            process_drop,
            processed_campaigns
        )


def process_steam_news(process_drop, processed_campaigns):
    for app_id, game in GAMES.items():
        try:
            news = fetch_news(app_id)

            for item in news:
                try:
                    title = html.unescape(
                        item.get("title", "")
                    ).strip()

                    link = item.get("url", "")

                    content = item.get("contents", "")

                    published = datetime.fromtimestamp(
                        item.get("date", 0),
                        timezone.utc
                    )

                    final_link = normalize_official_link(
                        link,
                        app_id,
                        title
                    )

                    process_content(
                        app_id,
                        title,
                        final_link,
                        content,
                        published,
                        process_drop,
                        processed_campaigns
                    )

                except Exception:
                    logging.exception(
                        "Steam article processing failed: %s",
                        item.get("title", "unknown")
                    )

        except Exception:
            logging.exception(
                "Steam news fetch failed for %s",
                game
            )


def check_for_drops(process_drop):
    logging.info("MTX Goblin checking GGG and Steam sources")

    processed_campaigns = set()

    # Сначала официальные новости GGG.
    process_official_rss(
        process_drop,
        processed_campaigns
    )

    # Затем Steam API как дополнительный источник.
    process_steam_news(
        process_drop,
        processed_campaigns
    )

    logging.info("MTX Goblin finished checking")
