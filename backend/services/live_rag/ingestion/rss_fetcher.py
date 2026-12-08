"""Public trend and news source adapters with visible per-source failures."""

import email.utils
import json
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Event, Lock
from time import monotonic
from typing import Any

from backend.config.settings import settings
from backend.utils.logging_config import logger

_GDELT_LOCK = Lock()
_GDELT_LAST_REQUEST_AT = 0.0
_GDELT_CACHE: dict[tuple[str, str], tuple[float, list[dict[str, Any]]]] = {}
_SOURCE_CACHE: dict[tuple[str, str, int], tuple[float, tuple[list[dict[str, Any]], list[dict[str, Any]]]]] = {}
_SOURCE_INFLIGHT: dict[tuple[str, str, int], Event] = {}
_SOURCE_CACHE_LOCK = Lock()
_SOURCE_CACHE_TTL = 600


class LiveRSSFetcher:
    """Fetch trends from no-key feeds and optional free-tier APIs."""

    USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 KilnStudio/1.0"

    def __init__(self):
        self.source_status: list[dict[str, Any]] = []

    def fetch_topic_feed(self, query: str, max_items: int = 15) -> list[dict[str, Any]]:
        items, _ = self.fetch_all(query, max_items)
        return items

    def fetch_all(self, query: str, max_items: int = 20, region: str | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        region = (region or settings.TRENDS_GEO or "IN").strip().upper()
        key = (query.strip().casefold(), region, max_items)
        with _SOURCE_CACHE_LOCK:
            cached = _SOURCE_CACHE.get(key)
            if cached and monotonic() - cached[0] < _SOURCE_CACHE_TTL:
                return ([dict(item) for item in cached[1][0]], [dict(row) for row in cached[1][1]])
            event = _SOURCE_INFLIGHT.get(key)
            owner = event is None
            if owner:
                event = Event()
                _SOURCE_INFLIGHT[key] = event
        if not owner:
            event.wait(timeout=120)
            with _SOURCE_CACHE_LOCK:
                cached = _SOURCE_CACHE.get(key)
                if cached:
                    return ([dict(item) for item in cached[1][0]], [dict(row) for row in cached[1][1]])
            return [], [{"source": "Trend refresh", "status": "error", "count": 0,
                         "items": 0, "message": "Another refresh did not finish; retry."}]
        try:
            data = self._fetch_all_uncached(query, max_items, region)
            with _SOURCE_CACHE_LOCK:
                _SOURCE_CACHE[key] = (monotonic(), data)
            return data
        finally:
            with _SOURCE_CACHE_LOCK:
                _SOURCE_INFLIGHT.pop(key, None)
                event.set()

    def _fetch_all_uncached(self, query: str, max_items: int, region: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Aggregate independent sources; one provider's outage does not block others."""
        if len(region) != 2 or not region.isalpha():
            raise ValueError("Region must be a two-letter ISO country code")
        self.source_status = []
        items: list[dict[str, Any]] = []
        providers = [
            ("Google Trends", lambda: self._google_trends(max_items, region)),
            ("Google News RSS", lambda: self._rss("https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": query, "hl": f"en-{region}", "gl": region, "ceid": f"{region}:en"}), max_items)),
            ("Hacker News", lambda: self._hacker_news(max_items)),
            ("GDELT News API", lambda: self._gdelt(query, max_items, region)),
            ("YouTube Trending", lambda: self._youtube(max_items, region)),
        ]
        if settings.REDDIT_CLIENT_ID and settings.REDDIT_CLIENT_SECRET:
            providers.append(("Reddit", lambda: self._reddit(query, max_items)))
        if settings.NEWS_API_KEY:
            providers.append(("NewsAPI", lambda: self._newsapi(query, max_items)))
        if not settings.YOUTUBE_API_KEY:
            self.source_status.append({"source": "YouTube Trending", "status": "not_configured", "count": 0, "items": 0,
                                       "message": "Add YOUTUBE_API_KEY to enable region-specific popular videos."})
            providers = [entry for entry in providers if entry[0] != "YouTube Trending"]
        with ThreadPoolExecutor(max_workers=len(providers)) as pool:
            futures = [(name, pool.submit(fetch)) for name, fetch in providers]
            for name, future in futures:
                try:
                    found = future.result()
                    items.extend(found)
                    count = len(found)
                    self.source_status.append({"source": name, "status": "ok" if found else "empty", "count": count, "items": count})
                except Exception as exc:
                    message = str(exc)[:260]
                    if "not configured" not in message.casefold():
                        logger.warning("Trend source %s failed (%s)", name, type(exc).__name__)
                    self.source_status.append({"source": name, "status": "error", "count": 0, "items": 0, "message": message})
        unique: dict[str, dict[str, Any]] = {}
        for item in items:
            key = (item.get("url") or item.get("title") or "").strip().casefold()
            if key:
                unique.setdefault(key, item)
        return list(unique.values())[:max_items * len(providers)], self.source_status

    def _request(self, url: str, headers: dict[str, str] | None = None) -> bytes:
        try:
            import httpx
            response = httpx.get(url, headers={"User-Agent": self.USER_AGENT,
                "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, application/json;q=0.9, */*;q=0.8",
                **(headers or {})}, timeout=15.0, follow_redirects=True)
            response.raise_for_status()
            return response.content
        except Exception as exc:
            raise RuntimeError(f"HTTP/network source fetch failed ({type(exc).__name__})") from exc

    def _rss(self, url: str, limit: int) -> list[dict[str, Any]]:
        raw = self._request(url)
        try:
            import feedparser
        except ImportError:
            # Keep public RSS usable in a disconnected workspace until the declared
            # feedparser dependency can be installed; installed builds use feedparser.
            root = ET.fromstring(raw)
            lname = lambda tag: tag.rsplit("}", 1)[-1].lower()
            nodes = [node for node in root.iter() if lname(node.tag) in {"item", "entry"}]
            entries = []
            for node in nodes[:limit]:
                fields = {lname(child.tag): child for child in node}
                link_node = fields.get("link")
                link = (link_node.attrib.get("href", "") if link_node is not None else "") or self._text(link_node)
                entries.append(self._item(self._text(fields.get("title")), link,
                    self._text(fields.get("source")) or urllib.parse.urlparse(link).netloc,
                    self._text(fields.get("pubdate") or fields.get("published") or fields.get("updated")),
                    self._text(fields.get("description") or fields.get("summary"))))
            return entries
        parsed = feedparser.parse(raw)
        result = []
        if getattr(parsed, "bozo", False) and not parsed.entries:
            raise RuntimeError("Feed response was not valid RSS/Atom")
        for entry in parsed.entries[:limit]:
            published = entry.get("published") or entry.get("updated") or ""
            summary = entry.get("summary") or ""
            source = entry.get("source", {}).get("title", "") or urllib.parse.urlparse(entry.get("link", "")).netloc
            result.append(self._item(entry.get("title", ""), entry.get("link", ""), source, published, summary))
        return result

    def _google_trends(self, limit: int, geo: str) -> list[dict[str, Any]]:
        return self._rss("https://trends.google.com/trending/rss?" + urllib.parse.urlencode({"geo": geo}), limit)

    def _hacker_news(self, limit: int) -> list[dict[str, Any]]:
        payload = json.loads(self._request("https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode({"tags": "front_page", "hitsPerPage": min(limit, 50)})))
        return [self._item(hit.get("title", ""), hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID','')}",
                           "Hacker News", hit.get("created_at", ""), hit.get("story_text", "")) for hit in payload.get("hits", [])]

    def _gdelt(self, query: str, limit: int, region: str) -> list[dict[str, Any]]:
        global _GDELT_LAST_REQUEST_AT
        cache_key = (query.strip().casefold(), region)
        with _GDELT_LOCK:
            now = monotonic()
            cached = _GDELT_CACHE.get(cache_key)
            if cached and now - cached[0] < 30:
                return [dict(item) for item in cached[1][:limit]]

            wait_seconds = 5 - (now - _GDELT_LAST_REQUEST_AT)
            if wait_seconds > 0:
                if cached:
                    return [dict(item) for item in cached[1][:limit]]
                raise RuntimeError(f"GDELT cooldown: retry in {wait_seconds:.1f}s (one request per 5 seconds)")

            _GDELT_LAST_REQUEST_AT = now
            url = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode({
                "query": query, "mode": "ArtList", "format": "json", "maxrecords": min(limit, 50), "sort": "DateDesc", "timespan": "7d", "sourcecountry": region
            })
            payload = json.loads(self._request(url))
            result = [self._item(row.get("title", ""), row.get("url", ""), row.get("domain", "GDELT"), row.get("seendate", ""), row.get("socialimage", ""))
                      for row in payload.get("articles", [])]
            _GDELT_CACHE[cache_key] = (monotonic(), result)
            return [dict(item) for item in result[:limit]]

    def _reddit(self, query: str, limit: int) -> list[dict[str, Any]]:
        # Reddit disabled public RSS in Nov 2026. Only use the official API when credentials exist.
        if not settings.REDDIT_CLIENT_ID or not settings.REDDIT_CLIENT_SECRET:
            raise RuntimeError("No approved Reddit Data API credentials configured; public Reddit RSS was discontinued")
        auth = urllib.request.Request("https://www.reddit.com/api/v1/access_token", data=urllib.parse.urlencode({"grant_type": "client_credentials"}).encode(), headers={
            "Authorization": "Basic " + __import__("base64").b64encode(f"{settings.REDDIT_CLIENT_ID}:{settings.REDDIT_CLIENT_SECRET}".encode()).decode(),
            "User-Agent": settings.REDDIT_USER_AGENT or self.USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"
        })
        with urllib.request.urlopen(auth, timeout=15) as response:
            token = json.loads(response.read()).get("access_token")
        url = "https://oauth.reddit.com/search?" + urllib.parse.urlencode({"q": query, "sort": "hot", "limit": min(limit, 100), "type": "link"})
        payload = json.loads(self._request(url, {"Authorization": f"Bearer {token}", "User-Agent": settings.REDDIT_USER_AGENT or self.USER_AGENT}))
        return [self._item(x["data"].get("title", ""), "https://reddit.com" + x["data"].get("permalink", ""), "Reddit", x["data"].get("created_utc", ""), x["data"].get("selftext", "")) for x in payload.get("data", {}).get("children", [])]

    def _youtube(self, limit: int, region: str) -> list[dict[str, Any]]:
        if not settings.YOUTUBE_API_KEY:
            raise RuntimeError("Set YOUTUBE_API_KEY for YouTube mostPopular; API key required (free quota, Google Cloud project)")
        url = "https://youtube.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode({"part": "snippet,statistics", "chart": "mostPopular", "videoCategoryId": "28", "regionCode": region, "maxResults": min(limit, 50), "key": settings.YOUTUBE_API_KEY})
        payload = json.loads(self._request(url))
        return [self._item(v.get("snippet", {}).get("title", ""), "https://youtube.com/watch?v=" + v.get("id", ""), v.get("snippet", {}).get("channelTitle", "YouTube"), v.get("snippet", {}).get("publishedAt", ""), v.get("snippet", {}).get("description", "")) for v in payload.get("items", [])]

    def _newsapi(self, query: str, limit: int) -> list[dict[str, Any]]:
        if not settings.NEWS_API_KEY:
            raise RuntimeError("NEWS_API_KEY not configured; Google News RSS and GDELT are the no-key news sources")
        url = "https://newsapi.org/v2/everything?" + urllib.parse.urlencode({"q": query, "sortBy": "publishedAt", "pageSize": min(limit, 100)})
        payload = json.loads(self._request(url, {"X-Api-Key": settings.NEWS_API_KEY}))
        return [self._item(a.get("title", ""), a.get("url", ""), (a.get("source") or {}).get("name", "NewsAPI"), a.get("publishedAt", ""), a.get("description", "")) for a in payload.get("articles", [])]

    @staticmethod
    def _item(title: str, url: str, source: str, published: str, summary: str = "") -> dict[str, Any]:
        dt = None
        if published:
            try:
                stamp = str(published)
                if len(stamp) == 14 and stamp.isdigit():
                    dt = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
                elif stamp.replace(".", "", 1).isdigit():
                    dt = datetime.fromtimestamp(float(stamp), timezone.utc)
                else:
                    dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            except (ValueError, TypeError, OverflowError):
                try:
                    dt = email.utils.parsedate_to_datetime(published)
                except (ValueError, TypeError):
                    pass
        if dt and dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt = dt or datetime.now(timezone.utc)
        return {"title": (title or "").strip(), "url": url or "", "source_name": source or "", "source_domain": urllib.parse.urlparse(url or "").netloc or source or "news-source.org", "published_at": dt.isoformat(), "pub_datetime": dt, "summary": (summary or title or "").strip(), "raw_content": f"{title}. {summary}"}

    @staticmethod
    def _text(node) -> str:
        return " ".join("".join(node.itertext()).split()) if node is not None else ""
