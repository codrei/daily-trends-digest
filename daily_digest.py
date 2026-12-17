"""Daily trends digest agent: reads 5 tech news feeds and writes a 5-bullet digest a brand could post from.

Usage:  set GEMINI_API_KEY, then  python daily_digest.py
Standard library only, so every step is visible below.
"""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

INDUSTRY = "technology"
FEEDS = {
    "TechCrunch": "https://techcrunch.com/feed/",
    "The Verge": "https://www.theverge.com/rss/index.xml",
    "Ars Technica": "https://feeds.arstechnica.com/arstechnica/index",
    "Wired": "https://www.wired.com/feed/rss",
    "Engadget": "https://www.engadget.com/rss.xml",
}
MODEL = "gemini-3.5-flash"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
PER_FEED = 10                    # newest stories read from each feed
MAX_AGE = timedelta(hours=36)    # "today's news": a story older than this is skipped
BULLETS = 5
OUT_DIR = Path(__file__).with_name("digests")
ATOM = "{http://www.w3.org/2005/Atom}"


def clean(text: str | None) -> str:
    """Feed summaries contain HTML: drop the tags, decode the entities, squeeze the spaces."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def parse_date(text: str | None):
    if not text:
        return None
    try:
        when = parsedate_to_datetime(text)            # RSS dates: "Tue, 15 Dec 2026 09:30:00 GMT"
    except (TypeError, ValueError):
        try:
            when = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))  # Atom dates: ISO 8601
        except ValueError:
            return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def parse_feed(data: bytes, source: str) -> list[dict]:
    """Read one feed, RSS or Atom, into plain dicts: source, title, link, summary, date."""
    items = []
    for node in ET.fromstring(data).iter():
        if node.tag == "item":                        # RSS 2.0
            title, link = node.findtext("title"), node.findtext("link")
            summary, when = node.findtext("description"), node.findtext("pubDate")
        elif node.tag == ATOM + "entry":              # Atom
            link_node = node.find(ATOM + "link[@rel='alternate']")
            if link_node is None:
                link_node = node.find(ATOM + "link")
            title = node.findtext(ATOM + "title")
            link = link_node.get("href") if link_node is not None else None
            summary = node.findtext(ATOM + "summary") or node.findtext(ATOM + "content")
            when = node.findtext(ATOM + "published") or node.findtext(ATOM + "updated")
        else:
            continue
        if title and link:
            items.append({"source": source, "title": clean(title), "link": link.strip(),
                          "summary": clean(summary)[:300], "date": parse_date(when)})
    return items


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "daily-trends-digest/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def collect(feeds=FEEDS, fetch_url=fetch, now=None) -> list[dict]:
    """STEP 1: read every feed. A feed that fails is skipped, so one broken site cannot stop the digest."""
    now = now or datetime.now(timezone.utc)
    items = []
    for source, url in feeds.items():
        try:
            found = parse_feed(fetch_url(url), source)
        except (urllib.error.URLError, TimeoutError, ET.ParseError, OSError) as error:
            print(f"skipped {source}: {error}", file=sys.stderr)
            continue
        found.sort(key=lambda i: i["date"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        fresh = [i for i in found if i["date"] and now - i["date"] <= MAX_AGE]
        items += fresh[:PER_FEED] or found[:3]        # a quiet day: fall back to the newest few
    return items


def build_prompt(items: list[dict]) -> str:
    stories = "\n".join(f"{n}. [{i['source']}] {i['title']}: {i['summary']}" for n, i in enumerate(items, 1))
    return (
        f"You write a daily trends digest for the social media team of a {INDUSTRY} brand. "
        f"From the numbered stories below pick the {BULLETS} most useful for a brand to react to today. "
        f"Reply with JSON only: a list of exactly {BULLETS} objects "
        '{"id": <story number>, "why": <one sentence: what happened and why it matters>, '
        '"post_idea": <one concrete post the brand could publish about it>}. '
        "Use each story at most once. Use only facts that are in the stories, no invented numbers.\n\n" + stories
    )


def call_gemini(prompt: str) -> str:
    """Send the prompt to Gemini and return its reply text (JSON, because of responseMimeType)."""
    body = json.dumps({
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4},
    }).encode()
    request = urllib.request.Request(
        URL, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]}
    )
    for attempt in range(1, 4):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.load(response)["candidates"][0]["content"]["parts"][0]["text"]
        except urllib.error.HTTPError as error:
            if error.code in (429, 500, 503) and attempt < 3:   # busy: wait and try again
                time.sleep(5 * attempt)
                continue
            sys.exit(f"Gemini returned HTTP {error.code}: {error.read().decode()[:300]}")
        except (TimeoutError, urllib.error.URLError) as error:   # no answer in time, or the network dropped
            if attempt < 3:
                print(f"Gemini did not answer ({error}), trying again", file=sys.stderr)
                time.sleep(5)
                continue
            sys.exit(f"Gemini did not answer after 3 tries: {error}. Run it again in a few minutes.")


def write_digest(items: list[dict], call_model=call_gemini, today=None) -> str:
    """STEP 2: the model picks and writes. STEP 3: my code checks it and adds the links itself."""
    picks = json.loads(call_model(build_prompt(items)))
    chosen, seen = [], set()
    for pick in picks if isinstance(picks, list) else []:
        n = pick.get("id") if isinstance(pick, dict) else None
        if isinstance(n, int) and 1 <= n <= len(items) and n not in seen and pick.get("why") and pick.get("post_idea"):
            seen.add(n)
            chosen.append((items[n - 1], pick))
    if len(chosen) < BULLETS:
        raise ValueError(f"the model gave {len(chosen)} usable bullets, need {BULLETS}")
    lines = [f"# Daily {INDUSTRY} trends digest, {today or datetime.now().date()}", ""]
    for story, pick in chosen[:BULLETS]:
        lines += [f"- **{story['title']}** ({story['source']}). {clean(pick['why'])}",
                  f"  Post idea: {clean(pick['post_idea'])}",
                  f"  Source: {story['link']}"]
    return "\n".join(lines) + "\n"


def main() -> None:
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("Set GEMINI_API_KEY first (see README).")
    items = collect()
    if len(items) < BULLETS:
        sys.exit(f"Only {len(items)} stories could be read, need at least {BULLETS}.")
    digest = write_digest(items)
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / f"digest-{datetime.now().date()}.md").write_text(digest, encoding="utf-8")
    print(digest)


if __name__ == "__main__":
    main()
