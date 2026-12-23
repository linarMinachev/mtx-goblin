
import urllib.request
import xml.etree.ElementTree as ET
import re
import html

RSS_URL = "https://www.pathofexile.com/news/rss"


def check_for_drops(process_drop):
    request = urllib.request.Request(
        RSS_URL,
        headers={"User-Agent": "MTX-Goblin/1.0"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        xml_data = response.read()

    root = ET.fromstring(xml_data)

    for item in root.findall(".//item"):
        title = html.unescape(item.findtext("title", "").strip())
        link = item.findtext("link", "").strip()
        description = html.unescape(
            item.findtext("description", "")
        )

        text = f"{title} {description}"

        if not re.search(r"\btwitch\s*drops?\b", text, re.IGNORECASE):
            continue

        if re.search(r"path of exile\s*2|\bpoe\s*2\b", text, re.IGNORECASE):
            game = "Path of Exile 2"
        elif re.search(r"path of exile\s*1|\bpoe\s*1\b", text, re.IGNORECASE):
            game = "Path of Exile 1"
        else:
            game = "Path of Exile (уточняется)"

        process_drop(game, title, link)
