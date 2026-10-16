# robots.txt Tester

A free, open-source rebuild of Google's retired robots.txt Tester.

Google [sunset its Search Console robots.txt Tester in 2023](https://developers.google.com/search/blog/2023/11/robots-meta-tag-tools). This brings it back, with faithful [RFC 9309](https://datatracker.ietf.org/doc/html/rfc9309) matching — and adds the thing the original never had: **a one-click matrix across AI crawlers** like GPTBot, ClaudeBot and PerplexityBot.

No tracking, no sign-up, no API keys. Paste a `robots.txt` or let the server fetch it live, then test any URL against any crawler.

![All-bots matrix: one URL tested against 21 search and AI crawlers, with the group each one obeys](docs/screenshot-matrix.png)

![Single test: BLOCKED for Googlebot, with the exact rule that decided it](docs/screenshot-single.png)

## Why another one

Most "robots.txt checkers" use Python's `urllib.robotparser`, which **does not support `*` and `$` wildcards** — so rules like `Disallow: /*?sessionid=` silently become no-ops and the checker says "allowed" when a real crawler would be blocked. This implements Google's actual matching rules instead:

- **One group wins.** A crawler obeys exactly the *most specific* matching `User-agent` group; all other groups (including `*`) are ignored for it. A `Googlebot` group also governs `Googlebot-Image` when no more-specific group exists.
- **Longest pattern wins.** Within that group, the longest matching path pattern decides.
- **Ties go to Allow** (least restrictive), matching Google.
- **`*` and `$` wildcards** are honoured (`*` = any sequence, trailing `$` = end-of-URL anchor).
- **Empty `Disallow:`** means allow-all and never blocks.

## Features

- **Single test** — URL + crawler → ALLOWED / BLOCKED with the *exact deciding rule* and the full list of matching rules ranked by specificity.
- **All-bots matrix** — test one URL against every well-known search and AI crawler at once.
- **Live fetch or paste** — pull a domain's `robots.txt` server-side (no CORS) or paste your own.
- **AI crawler aware** — Googlebot, Bingbot, GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot, Google-Extended, CCBot, Bytespider, Applebot-Extended and more.

## Run it

```bash
pip install -r requirements.txt
python app.py
# open http://localhost:5055
```

Set a different port with `PORT=8080 python app.py`.

## API

Both endpoints accept `robots_text` (raw text) **or** `fetch_domain` (fetched server-side).

```bash
# Single test
curl -s localhost:5055/api/test -H 'Content-Type: application/json' -d '{
  "test_url": "https://example.com/private/page",
  "user_agent": "Googlebot",
  "fetch_domain": "https://example.com"
}'

# All-bots matrix
curl -s localhost:5055/api/matrix -H 'Content-Type: application/json' -d '{
  "test_url": "https://example.com/private/page",
  "robots_text": "User-agent: *\nDisallow: /private/"
}'
```

`/api/test` returns the verdict, the deciding `matched_rule`, and every matching rule in `evaluated` (sorted by specificity). `/api/matrix` returns a per-crawler verdict array.

## How matching works (the short version)

```
robots.txt ──parse──> groups{ user-agent: {allow[], disallow[]} }
                          │
            select_group(groups, "GPTBot")   # most-specific UA prefix, else "*"
                          │
        for each allow/disallow matching the URL path (with */$ wildcards):
            keep the longest pattern; on a tie, Allow beats Disallow
                          │
                    ALLOWED / BLOCKED + the deciding rule
```

## More free tools

An SEO crawler, the SEO Side Panel Chrome extension, a WordPress plugin and more from the same maker: **[puneetindersingh.github.io](https://puneetindersingh.github.io/)**

## License

MIT © Puneet Singh
