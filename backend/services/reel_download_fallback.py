"""Optional no-cost fallback for downloading public Instagram Reels.

After yt-dlp fails, this sends only the public Reel URL to InDown. It never
sends Kiln credentials, Instagram cookies, or Telegram data.
"""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

from backend.config.settings import settings

RESOLVER_URL = "https://indown.io/reels"
RESOLVER_POST_URL = "https://indown.io/download"
MAX_PAGE_BYTES = 3 * 1024 * 1024
MAX_VIDEO_BYTES = 250 * 1024 * 1024
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


class _FormAndLinks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.fields: dict[str, str] = {}
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("name"):
            self.fields[attrs["name"]] = attrs.get("value", "")
        if tag in {"a", "source", "video"}:
            for key in ("href", "src", "data-url"):
                if attrs.get(key):
                    self.links.append(attrs[key])


def _allowed_download_host(host: str) -> bool:
    host = host.lower().rstrip(".")
    return (host == "indown.io" or host.endswith(".indown.io")
            or host == "cdninstagram.com" or host.endswith(".cdninstagram.com")
            or host == "fbcdn.net" or host.endswith(".fbcdn.net"))


def _read_page(response: requests.Response) -> str:
    length = response.headers.get("Content-Length")
    if length and int(length) > MAX_PAGE_BYTES:
        raise RuntimeError("The Instagram resolver returned an unexpectedly large page")
    chunks = []
    size = 0
    for chunk in response.iter_content(32 * 1024):
        size += len(chunk)
        if size > MAX_PAGE_BYTES:
            raise RuntimeError("The Instagram resolver page exceeded the size limit")
        chunks.append(chunk)
    return b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")


def _get_stream(session: requests.Session, url: str) -> requests.Response:
    """Follow resolver/CDN redirects while restricting destination hosts."""
    current = url
    for _ in range(5):
        parsed = urlparse(current)
        if parsed.scheme != "https" or not _allowed_download_host(parsed.hostname or ""):
            raise RuntimeError("The resolver returned a download link on an unsupported host")
        response = session.get(current, stream=True, timeout=(10, 45), allow_redirects=False)
        if response.is_redirect or response.is_permanent_redirect:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise RuntimeError("The resolver returned an invalid redirect")
            current = urljoin(current, location)
            continue
        response.raise_for_status()
        return response
    raise RuntimeError("The resolver returned too many redirects")


def download_public_reel(url: str, destination: Path) -> Path:
    """Resolve and download a public Instagram Reel to a bounded temp file."""
    if not settings.KILN_REEL_FALLBACK_ENABLED:
        raise RuntimeError("The Instagram fallback is disabled in Kiln settings")
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (host == "instagram.com" or host.endswith(".instagram.com")):
        raise ValueError("The fallback accepts Instagram URLs only")

    session = requests.Session()
    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    })
    try:
        with session.get(RESOLVER_URL, timeout=(10, 20), stream=True) as response:
            response.raise_for_status()
            page = _read_page(response)
        form = _FormAndLinks()
        form.feed(page)
        referer = form.fields.get("referer", "")
        token = form.fields.get("_token", "")
        if not referer or not token:
            raise RuntimeError("The Instagram resolver form changed and could not be read")

        with session.post(RESOLVER_POST_URL,
                          data={"referer": referer, "_token": token, "link": url},
                          timeout=(10, 30), stream=True) as response:
            response.raise_for_status()
            result_page = _read_page(response)
        result = _FormAndLinks()
        result.feed(result_page)
        candidates = []
        for candidate in result.links:
            absolute = urljoin(RESOLVER_POST_URL, candidate.replace("&amp;", "&"))
            if _allowed_download_host(urlparse(absolute).hostname or ""):
                candidates.append(absolute)
        if not candidates:
            raise RuntimeError("The Instagram resolver did not return a public video link")

        destination = Path(destination)
        for candidate in candidates[:4]:
            try:
                with _get_stream(session, candidate) as response:
                    length = response.headers.get("Content-Length")
                    if length and int(length) > MAX_VIDEO_BYTES:
                        raise RuntimeError("The Reel exceeds Kiln's 250 MB download limit")
                    content_type = response.headers.get("Content-Type", "").lower()
                    size = 0
                    signature = bytearray()
                    with destination.open("wb") as output:
                        for chunk in response.iter_content(1024 * 1024):
                            if not chunk:
                                continue
                            size += len(chunk)
                            if size > MAX_VIDEO_BYTES:
                                raise RuntimeError("The Reel exceeds Kiln's 250 MB download limit")
                            if len(signature) < 64:
                                signature.extend(chunk[:64 - len(signature)])
                            output.write(chunk)
                    if size < 1024 or ("video/" not in content_type and b"ftyp" not in signature):
                        destination.unlink(missing_ok=True)
                        continue
                    return destination
            except Exception:
                destination.unlink(missing_ok=True)
        raise RuntimeError("The resolver did not provide a downloadable MP4 Reel")
    except requests.RequestException as exc:
        raise RuntimeError(f"The free Instagram resolver could not be reached ({type(exc).__name__})") from exc
    finally:
        session.close()
