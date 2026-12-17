import io
import json
import os
import unittest
import urllib.error
from unittest import mock
from datetime import datetime, timezone

import daily_digest as d

NOW = datetime(2026, 12, 16, 8, 0, tzinfo=timezone.utc)

RSS = b"""<rss version="2.0"><channel>
<item><title>Chip &amp; AI deal</title><link>https://a.example/1</link>
<description>&lt;p&gt;Two firms &lt;b&gt;agree&lt;/b&gt; a deal.&lt;/p&gt;</description><pubDate>Wed, 16 Dec 2026 06:00:00 GMT</pubDate></item>
<item><title>Old story</title><link>https://a.example/old</link><description>x</description><pubDate>Mon, 01 Dec 2026 06:00:00 GMT</pubDate></item>
<item><title>No link here</title></item></channel></rss>"""

ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Phone launch</title><link rel="alternate" href="https://b.example/2"/><link rel="self" href="https://b.example/self"/>
<summary>A new phone.</summary><published>2026-12-16T05:30:00Z</published></entry></feed>"""


def story(n):
    return {"source": "S", "title": f"Story {n}", "link": f"https://x.example/{n}", "summary": "s", "date": NOW}


def picks(ids):
    return json.dumps([{"id": i, "why": f"why {i}", "post_idea": f"idea {i}"} for i in ids])


class DigestTests(unittest.TestCase):
    def test_rss_is_read_and_html_is_cleaned(self):
        items = d.parse_feed(RSS, "A")
        self.assertEqual([i["title"] for i in items], ["Chip & AI deal", "Old story"])  # the item without a link is skipped
        self.assertEqual(items[0]["summary"], "Two firms agree a deal.")
        self.assertEqual(items[0]["date"], datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc))

    def test_atom_uses_the_alternate_link(self):
        items = d.parse_feed(ATOM, "B")
        self.assertEqual(items[0]["link"], "https://b.example/2")
        self.assertEqual(items[0]["date"], datetime(2026, 12, 16, 5, 30, tzinfo=timezone.utc))

    def test_collect_drops_old_stories_and_survives_a_broken_feed(self):
        def fake_fetch(url):
            if "broken" in url:
                raise urllib.error.URLError("down")
            return RSS if "rss" in url else ATOM
        items = d.collect({"A": "https://rss", "B": "https://atom", "C": "https://broken"}, fake_fetch, now=NOW)
        self.assertEqual(sorted(i["title"] for i in items), ["Chip & AI deal", "Phone launch"])

    def test_digest_has_five_bullets_with_links_taken_from_my_data(self):
        items = [story(n) for n in range(1, 9)]
        text = d.write_digest(items, lambda prompt: picks([3, 1, 8, 5, 2]), today="2026-12-16")
        self.assertEqual(text.count("- **"), 5)
        self.assertIn("Source: https://x.example/3", text)
        self.assertNotIn("https://x.example/4", text)   # a story the model did not pick is not in the digest

    def test_a_made_up_story_number_or_a_repeat_is_not_accepted(self):
        items = [story(n) for n in range(1, 9)]
        with self.assertRaises(ValueError):
            d.write_digest(items, lambda prompt: picks([1, 1, 2, 3, 99]))

    def test_too_few_bullets_is_an_error_not_a_short_digest(self):
        with self.assertRaises(ValueError):
            d.write_digest([story(n) for n in range(1, 9)], lambda prompt: picks([1, 2, 3]))

    def test_a_slow_gemini_is_retried_then_gives_up_with_a_clear_message(self):
        reply = io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}).encode())
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), mock.patch("daily_digest.time.sleep"):
            with mock.patch("daily_digest.urllib.request.urlopen", side_effect=[TimeoutError("slow"), TimeoutError("slow"), reply]):
                self.assertEqual(d.call_gemini("hi"), "[]")                  # two timeouts, then it works
            with mock.patch("daily_digest.urllib.request.urlopen", side_effect=TimeoutError("slow")):
                with self.assertRaises(SystemExit) as stop:
                    d.call_gemini("hi")
        self.assertIn("did not answer after 3 tries", str(stop.exception))


if __name__ == "__main__":
    unittest.main()
