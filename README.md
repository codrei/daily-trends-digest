# Daily trends digest agent

A small Python script that reads 5 technology news feeds (TechCrunch, The Verge, Ars Technica, Wired, Engadget), asks an AI model (Gemini) to pick the 5 stories a tech brand could react to today, and writes a 5-bullet digest. Each bullet has a one-sentence summary, a post idea and the source link. Standard library only, no packages to install.

Built with AI assistance (Claude). I ran it against the real Gemini API; the digest from that run is in `digests/`.

## Run it

1. Get a free API key from [Google AI Studio](https://aistudio.google.com/apikey).
2. Set it as an environment variable (never put it in the code):
   - Windows PowerShell: `$env:GEMINI_API_KEY="your-key"`
   - macOS / Linux: `export GEMINI_API_KEY="your-key"`
3. Run it:

```
python daily_digest.py
```

It prints the digest and saves it as `digests/digest-YYYY-MM-DD.md`.

Tests (no API key and no internet needed, the feeds and the model are replaced by fakes): `python -m unittest`

## How it works

1. **Read the feeds.** `collect()` downloads each feed and `parse_feed()` turns RSS and Atom into plain stories (source, title, link, summary, date). It keeps the newest 10 stories from the last 36 hours per feed. If a feed is down it is skipped, so one broken site does not stop the digest.
2. **The model picks and writes.** `build_prompt()` sends the numbered stories to Gemini and asks for JSON: five story numbers, each with a one-sentence reason and one post idea. The model sees only the title and the first 300 characters of each summary.
3. **My code checks the answer.** `write_digest()` accepts a pick only if its story number exists and is not repeated, and it needs exactly 5 usable picks. The titles and links are copied from the feed data by my code, never from the model, so a link in the digest is always a real link from a real feed. If the model gives fewer than 5 usable picks the script stops with an error instead of printing a short digest.

## Run it every day

The script makes one digest per run, so "daily" means running it once a day. On Windows, with `GEMINI_API_KEY` saved as a user environment variable (`setx GEMINI_API_KEY "your-key"`), schedule it for 8:00 a.m.:

```
schtasks /create /sc daily /st 08:00 /tn "Daily trends digest" /tr "python C:\path\to\daily_digest.py"
```

The computer has to be on at that time.

## Limits

- It covers technology only. To use another industry, change `INDUSTRY` and the five addresses in `FEEDS`.
- The model picks from titles and short summaries, not the full articles, so it can miss why a story matters.
- Two sites often cover the same story, and nothing removes the duplicate yet. The prompt only forbids picking the same story number twice.
- It uses Gemini's free tier, so it can fail with a quota error (HTTP 429) when the free limit is reached. The script retries a busy or slow model twice (a call that gets no answer in 90 seconds counts as slow), then prints the error and stops.

## Files

- `daily_digest.py`: the script (`collect`, `write_digest`, `main`)
- `test_daily_digest.py`: tests with fake feeds and a fake model
- `digests/`: the saved digests

## License

MIT. See `LICENSE`.

## Author

Marco Andrei R. Belen, Computer Science (Machine Learning) student, NU Lipa

[Portfolio](https://marcobelen.vercel.app) · [GitHub](https://github.com/codrei) · [LinkedIn](https://www.linkedin.com/in/marco-andrei-belen/)
