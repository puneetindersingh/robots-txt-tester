"""robots.txt Tester — a free, open-source rebuild of Google's retired tester.

Google sunset its Search Console robots.txt Tester in 2023. This rebuilds it with
faithful RFC 9309 matching:

  * the most-specific matching user-agent group wins (and ONLY that group applies),
  * within that group, the longest path pattern wins,
  * on a tie, Allow beats Disallow (least restrictive),
  * `*` (any sequence) and `$` (end-of-URL anchor) wildcards are honoured.

No external services, no tracking, no API keys. Paste a robots.txt or let the server
fetch it live, then test any URL against any crawler — including AI crawlers like
GPTBot, ClaudeBot and PerplexityBot.
"""
import re
from urllib.parse import urlparse

import requests
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

# Well-known crawlers, grouped for the UI and the "test across all bots" matrix.
SEARCH_ENGINE_UAS = [
    'Googlebot', 'Googlebot-Image', 'Bingbot', 'DuckDuckBot', 'YandexBot', 'Baiduspider',
]
AI_CRAWLER_UAS = [
    'GPTBot', 'OAI-SearchBot', 'ChatGPT-User',          # OpenAI
    'ClaudeBot', 'Claude-User', 'Claude-SearchBot',      # Anthropic
    'PerplexityBot', 'Perplexity-User',                  # Perplexity
    'Google-Extended',                                   # Google AI / Gemini
    'CCBot',                                             # Common Crawl
    'Bytespider',                                        # ByteDance
    'Applebot-Extended',                                 # Apple Intelligence
    'Amazonbot', 'Meta-ExternalAgent', 'cohere-ai',
]
ALL_UAS = SEARCH_ENGINE_UAS + AI_CRAWLER_UAS


def robots_pattern_match(pattern, url):
    """robots.txt path matcher per Google's spec.

    `*` matches any sequence, a trailing `$` anchors the end of the URL, everything
    else is literal (including `?`). Anchored at the start of the path; a leading `*`
    lets it match anywhere. Tests path+query first, then the full URL, so callers can
    pass either form.
    """
    p = (pattern or '').strip()
    if not p:
        return False
    end_anchor = p.endswith('$')
    if end_anchor:
        p = p[:-1]
    rx = '.*'.join(re.escape(part) for part in p.split('*'))
    if end_anchor:
        rx += r'\Z'
    rx = '^' + rx
    try:
        prog = re.compile(rx)
    except re.error:
        return False
    parsed = urlparse(url)
    path_q = parsed.path + (('?' + parsed.query) if parsed.query else '')
    return bool(prog.match(path_q) or prog.match(url))


def parse_robots_groups(robots_text):
    """Parse robots.txt into {lower_user_agent: {'disallow': [...], 'allow': [...]}}.

    Consecutive `User-agent:` lines share the rule block that follows them, per spec.
    """
    groups = {}
    current = []
    starting_group = True
    for raw in (robots_text or '').splitlines():
        line = raw.split('#', 1)[0].strip()
        if not line or ':' not in line:
            continue
        key, _, value = line.partition(':')
        key = key.strip().lower()
        value = value.strip()
        if key == 'user-agent':
            if not starting_group:
                current = []
                starting_group = True
            ua = value.lower()
            current.append(ua)
            groups.setdefault(ua, {'disallow': [], 'allow': []})
        elif key in ('disallow', 'allow'):
            starting_group = False
            for ua in current:
                groups[ua][key].append(value)
        else:
            starting_group = False
    return groups


def select_group(groups, user_agent):
    """Pick the one group that applies to `user_agent`, Google-style.

    The applicable group is the one whose user-agent token is the most specific
    (longest) case-insensitive prefix of the crawler name. So a `Googlebot` group also
    governs `Googlebot-Image` (when no `Googlebot-Image` group exists), but a
    `Googlebot-News` group never governs plain `Googlebot`. Falls back to `*`.
    """
    ua = (user_agent or '').strip().lower()
    best_token, best_group, best_len = None, None, -1
    for token, group in groups.items():
        if token == '*':
            continue
        if ua.startswith(token) and len(token) > best_len:
            best_token, best_group, best_len = token, group, len(token)
    if best_group is not None:
        return best_token, best_group
    if '*' in groups:
        return '*', groups['*']
    return None, None


def test_url(robots_text, url, user_agent):
    """Decide if `url` is allowed for `user_agent` and return the deciding rule."""
    groups = parse_robots_groups(robots_text)
    token, group = select_group(groups, user_agent)
    if group is None:
        return {
            'allowed': True, 'ua_group': None, 'matched_rule': None,
            'reason': 'No matching user-agent group and no "*" group — allowed by default.',
            'evaluated': [],
        }

    evaluated, best = [], None
    for directive in ('allow', 'disallow'):
        for pattern in group.get(directive, []):
            patt = (pattern or '').strip()
            if directive == 'disallow' and patt == '':
                continue  # empty Disallow = allow all
            if not robots_pattern_match(patt or '/', url):
                continue
            row = {'directive': directive.title(), 'pattern': pattern, 'specificity': len(patt)}
            evaluated.append(row)
            if best is None or row['specificity'] > best['specificity'] or (
                row['specificity'] == best['specificity']
                and directive == 'allow' and best['directive'] == 'Disallow'):
                best = row

    if best is None:
        return {
            'allowed': True, 'ua_group': token, 'matched_rule': None,
            'reason': f'No rule in the "{token}" group matches this path — allowed by default.',
            'evaluated': [],
        }

    allowed = best['directive'] == 'Allow'
    reason = (f'{"Allowed" if allowed else "Blocked"} by `{best["directive"]}: {best["pattern"]}` '
              f'in the "{token}" group (most specific matching rule).')
    return {
        'allowed': allowed, 'ua_group': token, 'matched_rule': best, 'reason': reason,
        'evaluated': sorted(evaluated, key=lambda r: -r['specificity']),
    }


def fetch_robots(domain):
    """Fetch a domain's robots.txt server-side (no CORS). Returns (text, meta, error)."""
    target = domain if domain.startswith('http') else 'https://' + domain.lstrip('/')
    parsed = urlparse(target)
    if not parsed.netloc:
        return '', None, 'invalid domain'
    robots_url = f'{parsed.scheme}://{parsed.netloc}/robots.txt'
    try:
        resp = requests.get(robots_url, timeout=10, allow_redirects=True,
                            headers={'User-Agent': 'Mozilla/5.0 (compatible; robots-txt-tester)'})
        return (resp.text or '')[:100000], {
            'url': robots_url, 'status': resp.status_code, 'length': len(resp.text or ''),
        }, None
    except Exception as e:
        return '', None, f'could not fetch {robots_url}: {str(e)[:150]}'


def _resolve(data):
    """Shared input handling for /api/test and /api/matrix."""
    robots_text = data.get('robots_text') or ''
    fetch_domain = (data.get('fetch_domain') or '').strip()
    url = (data.get('test_url') or '').strip()
    if url and not url.startswith('http'):
        url = 'https://' + url.lstrip('/')
    fetched = None
    if not robots_text.strip() and fetch_domain:
        robots_text, fetched, err = fetch_robots(fetch_domain)
        if err:
            return None, None, None, err
    return robots_text, url, fetched, None


@app.route('/')
def index():
    return render_template('index.html', search_uas=SEARCH_ENGINE_UAS, ai_uas=AI_CRAWLER_UAS)


@app.route('/api/test', methods=['POST'])
def api_test():
    data = request.json or {}
    user_agent = (data.get('user_agent') or '*').strip() or '*'
    robots_text, url, fetched, err = _resolve(data)
    if err:
        return jsonify({'error': err}), 200
    if not url:
        return jsonify({'error': 'test_url required'}), 400
    if not robots_text.strip():
        return jsonify({'error': 'Provide robots_text or a fetch_domain that returns a robots.txt'}), 400
    result = test_url(robots_text, url, user_agent)
    result.update({'fetched': fetched, 'test_url': url, 'user_agent': user_agent})
    return jsonify(result)


@app.route('/api/matrix', methods=['POST'])
def api_matrix():
    """Test one URL across every well-known search + AI crawler at once."""
    data = request.json or {}
    robots_text, url, fetched, err = _resolve(data)
    if err:
        return jsonify({'error': err}), 200
    if not url:
        return jsonify({'error': 'test_url required'}), 400
    if not robots_text.strip():
        return jsonify({'error': 'Provide robots_text or a fetch_domain that returns a robots.txt'}), 400

    def row(ua, kind):
        r = test_url(robots_text, url, ua)
        return {'user_agent': ua, 'kind': kind, 'allowed': r['allowed'],
                'ua_group': r['ua_group'], 'reason': r['reason']}

    results = ([row(ua, 'search') for ua in SEARCH_ENGINE_UAS]
               + [row(ua, 'ai') for ua in AI_CRAWLER_UAS])
    return jsonify({'results': results, 'fetched': fetched, 'test_url': url})


if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 5055))
    app.run(host='0.0.0.0', port=port, debug=False)
