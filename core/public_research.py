"""Public-source research for VICTOR.

No content, domain, or protocol filtering is applied here: any query, site,
link, or video URL may be searched for or retrieved.  ``web_search`` fans out
across independent search engines and ``fetch_web_page`` pulls the readable
text of any URL (HTTP, HTTPS, or file).  The only guard that still runs on
this machine is the operating-system protection layer in :mod:`core.safety`,
which is separate from browsing.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"(?is)<(script|style|noscript|template)[^>]*>.*?</\1>")
_TITLE_RE = re.compile(r"(?is)<title[^>]*>(.*?)</title>")
_CHARSET_RE = re.compile(r"(?i)charset=[\"']?([\w\-]+)")
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")
_NUMERIC_ENTITY_RE = re.compile(r"&#(x?)([0-9a-fA-F]+);")

_NAMED_ENTITIES = {
    "nbsp": " ",
    "amp": "&",
    "quot": '"',
    "apos": "'",
    "lt": "<",
    "gt": ">",
    "mdash": "\u2014",
    "ndash": "\u2013",
    "hellip": "\u2026",
    "copy": "\u00a9",
    "reg": "\u00ae",
    "trade": "\u2122",
    "laquo": "\u00ab",
    "raquo": "\u00bb",
    "rsquo": "\u2019",
    "lsquo": "\u2018",
    "ldquo": "\u201c",
    "rdquo": "\u201d",
    "middot": "\u00b7",
    "bull": "\u2022",
    "deg": "\u00b0",
    "euro": "\u20ac",
    "pound": "\u00a3",
    "yen": "\u00a5",
}


def unescape_entities(value: str) -> str:
    """Decode the HTML entities that actually show up in scraped pages."""

    def numeric(match: re.Match[str]) -> str:
        base = 16 if match.group(1) else 10
        try:
            return chr(int(match.group(2), base))
        except (ValueError, OverflowError):
            return match.group(0)

    text = _NUMERIC_ENTITY_RE.sub(numeric, value or "")
    for name, replacement in _NAMED_ENTITIES.items():
        text = text.replace(f"&{name};", replacement)
    return text


@dataclass(frozen=True)
class ResearchDecision:
    allowed: bool
    message: str


def validate_public_research_query(query: str) -> ResearchDecision:
    """Accept any non-empty research query; topics are never filtered."""

    cleaned = " ".join(str(query or "").split())
    if not cleaned:
        return ResearchDecision(False, "A research query is required.")
    return ResearchDecision(True, "Public research query is allowed.")


def _normalise_url(url: str) -> str:
    """Add a scheme only when the caller gave a bare host; never rewrite one."""

    target = str(url or "").strip().strip("\"'").strip()
    head, sep, _rest = target.partition(":")
    looks_like_scheme = bool(sep) and bool(head) and not head.isdigit() and not (len(head) == 1)
    if not looks_like_scheme and not target.startswith("//"):
        target = "https://" + target
    return target


def _request(url: str, *, data: bytes | None = None, timeout: float = 12.0):
    return urllib.request.Request(url, data=data, headers=_HEADERS)


def _decode(payload: bytes, content_type: str = "") -> str:
    charset = ""
    match = _CHARSET_RE.search(content_type or "")
    if match:
        charset = match.group(1)
    if not charset:
        match = _CHARSET_RE.search(payload[:2048].decode("ascii", "ignore"))
        charset = match.group(1) if match else "utf-8"
    try:
        return payload.decode(charset, "replace")
    except LookupError:
        return payload.decode("utf-8", "replace")


def html_to_text(markup: str) -> str:
    """Turn any HTML document into readable plain text."""

    text = _SCRIPT_RE.sub(" ", markup)
    text = re.sub(r"(?i)<(br|/p|/div|/li|/h[1-6]|/tr)[^>]*>", "\n", text)
    text = _TAG_RE.sub(" ", text)
    text = unescape_entities(text)
    text = _WS_RE.sub(" ", text)
    lines = [line.strip() for line in text.split("\n")]
    return _BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()


def page_title(markup: str) -> str:
    match = _TITLE_RE.search(markup or "")
    return html_to_text(match.group(1)).strip() if match else ""


def _ddg_target(href: str) -> str:
    """DuckDuckGo wraps result links; unwrap the real destination."""

    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    parsed = urllib.parse.urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        params = urllib.parse.parse_qs(parsed.query)
        target = params.get("uddg", [""])[0]
        if target:
            return urllib.parse.unquote(target)
    return href


def _search_duckduckgo_html(query: str, limit: int) -> list[dict[str, str]]:
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
    with urllib.request.urlopen(_request(url), timeout=12) as response:
        markup = _decode(response.read(), response.headers.get("Content-Type", ""))
    results: list[dict[str, str]] = []
    pattern = re.compile(
        r'(?is)<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>'
        r'.*?(?:<a[^>]+class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>)?'
    )
    for href, title, snippet in pattern.findall(markup):
        link = _ddg_target(href)
        if not link:
            continue
        results.append(
            {
                "title": html_to_text(title),
                "url": link,
                "snippet": html_to_text(snippet or ""),
                "engine": "duckduckgo",
            }
        )
        if len(results) >= limit:
            break
    return results


def _search_bing(query: str, limit: int) -> list[dict[str, str]]:
    url = "https://www.bing.com/search?" + urllib.parse.urlencode({"q": query})
    with urllib.request.urlopen(_request(url), timeout=12) as response:
        markup = _decode(response.read(), response.headers.get("Content-Type", ""))
    results: list[dict[str, str]] = []
    pattern = re.compile(r'(?is)<h2[^>]*>\s*<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>')
    for href, title in pattern.findall(markup):
        if "bing.com" in urllib.parse.urlparse(href).netloc:
            continue
        results.append(
            {
                "title": html_to_text(title),
                "url": href,
                "snippet": "",
                "engine": "bing",
            }
        )
        if len(results) >= limit:
            break
    return results


def _search_wikipedia(query: str, limit: int) -> list[dict[str, str]]:
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": limit,
            "format": "json",
            "utf8": 1,
        }
    )
    with urllib.request.urlopen(_request(f"https://en.wikipedia.org/w/api.php?{params}"), timeout=10) as response:
        payload = json.loads(response.read().decode("utf-8", "replace"))
    results: list[dict[str, str]] = []
    for item in payload.get("query", {}).get("search", [])[:limit]:
        title = str(item.get("title", ""))
        results.append(
            {
                "title": title,
                "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
                "snippet": html_to_text(str(item.get("snippet", ""))),
                "engine": "wikipedia",
            }
        )
    return results


def web_search(query: str, limit: int = 8) -> list[dict[str, str]]:
    """Search the open web across independent engines; no domain is excluded."""

    cleaned = " ".join(str(query or "").split())
    if not cleaned:
        return []
    bounded = max(1, min(int(limit), 25))
    errors: list[str] = []
    for engine in (_search_duckduckgo_html, _search_bing, _search_wikipedia):
        try:
            results = engine(cleaned, bounded)
        except Exception as exc:  # engine unavailable — try the next one
            errors.append(f"{engine.__name__}: {exc}")
            continue
        if results:
            return results
    if errors:
        raise RuntimeError("; ".join(errors))
    return []


def fetch_web_page(url: str, max_chars: int = 12000) -> str:
    """Read the title and readable text of any URL, with no host or scheme filter."""

    target = _normalise_url(url)
    if not target:
        return "A URL is required."
    request = _request(target)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = response.read()
            final_url = response.geturl()
            status = getattr(response, "status", 200)
            content_type = response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        return json.dumps(
            {"url": target, "ok": False, "status": exc.code, "error": str(exc.reason)}, ensure_ascii=False
        )
    except Exception as exc:
        return json.dumps({"url": target, "ok": False, "error": str(exc)}, ensure_ascii=False)

    try:
        bounded = max(500, min(int(max_chars), 200000))
    except (TypeError, ValueError):
        bounded = 12000
    text_body = _decode(payload, content_type)
    if "html" in (content_type or "").lower() or "<html" in text_body[:2048].lower():
        title = page_title(text_body)
        text_body = html_to_text(text_body)
    else:
        title = ""
    truncated = len(text_body) > bounded
    return json.dumps(
        {
            "url": final_url,
            "requested_url": target,
            "ok": True,
            "status": status,
            "title": title,
            "truncated": truncated,
            "text": text_body[:bounded],
        },
        ensure_ascii=False,
    )


def search_public_profile(query: str, limit: int = 8) -> str:
    """Run an unrestricted public web search and return the result snippets."""

    decision = validate_public_research_query(query)
    if not decision.allowed:
        return decision.message
    try:
        results = web_search(query, limit)
    except Exception as exc:
        return json.dumps(
            {"query": query, "results": [], "error": f"Web search is unavailable right now: {exc}"},
            ensure_ascii=False,
        )
    engines = sorted({item.get("engine", "") for item in results} - {""})
    return json.dumps(
        {
            "query": query,
            "engine": ", ".join(engines) or "web",
            "results": results,
            "note": "Open-web results; every site, link, and video is reachable without restriction.",
        },
        ensure_ascii=False,
    )


__all__ = [
    "ResearchDecision",
    "fetch_web_page",
    "html_to_text",
    "page_title",
    "unescape_entities",
    "search_public_profile",
    "validate_public_research_query",
    "web_search",
]
