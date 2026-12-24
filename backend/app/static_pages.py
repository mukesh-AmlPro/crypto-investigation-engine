"""Pages and their scripts, styles and fonts, served so that an unchanged file is not asked for again.

The dashboard loads about ninety small files. With `no-cache` a browser has to ask about each one on every visit, which took five seconds
on a distant connection although nothing was sent. Here each page names its files with a fingerprint of their content (`app.js?v=3f2a…`).
A request with the current fingerprint may be kept for a year; when a file changes, its name in the page changes too, so an update shows
on the next load. The page itself, and any request without the right fingerprint, is still checked every time.
"""
import hashlib
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs

from starlette.responses import HTMLResponse, Response
from starlette.staticfiles import StaticFiles

YEAR = "public, max-age=31536000, immutable"
FONTS = "public, max-age=2592000"  # font files are never edited in place
_TAG = re.compile(r'(<(?:script|link)\b[^>]*?\b(?:src|href)=")([^"?#:]+\.(?:js|css))(")')

_PART = re.compile(r"<!--site:(header|footer)-->")  # one header and one footer for all public pages: frontend/partials/


@lru_cache(maxsize=512)
def _digest(path: str, mtime: int, size: int) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def fingerprint(path: Path) -> str | None:
    try:
        stat = path.stat()
        return _digest(str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return None


def _local(directory: Path, address: str) -> Path | None:
    """The file behind an address in a page: `app.js` or `/dashboard/app.js`. Anything outside the folder is left alone."""
    if address.startswith("/") and not address.startswith("/dashboard/"):
        return None
    path = (directory / address.removeprefix("/dashboard/")).resolve()
    return path if path.is_relative_to(directory.resolve()) and path.is_file() else None


def render(page: Path) -> str:
    def name(match):
        path = _local(page.parent, match[2])
        mark = fingerprint(path) if path else None
        return f"{match[1]}{match[2]}?v={mark}{match[3]}" if mark else match[0]
    text = _PART.sub(lambda m: (page.parent / "partials" / f"{m[1]}.html").read_text(encoding="utf-8").strip(), page.read_text(encoding="utf-8"))
    return _TAG.sub(name, text)


def html(page: Path, *, if_none_match: str | None = None, status_code: int = 200) -> Response:
    text = render(page)
    tag = f'"{hashlib.sha256(text.encode()).hexdigest()[:24]}"'
    headers = {"ETag": tag, "Cache-Control": "no-cache"}
    if status_code == 200 and if_none_match and tag in {t.strip().removeprefix("W/") for t in if_none_match.split(",")}:
        return Response(status_code=304, headers=headers)
    return HTMLResponse(text, status_code=status_code, headers=headers)


class PageFiles(StaticFiles):
    def file_response(self, full_path, stat_result, scope, status_code=200):
        path = Path(full_path)
        if path.suffix == ".html":
            sent = dict(scope.get("headers") or [])
            return html(path, if_none_match=sent.get(b"if-none-match", b"").decode("latin-1"), status_code=status_code)
        response = super().file_response(full_path, stat_result, scope, status_code)
        asked = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("v", [""])[0]
        if path.suffix in (".js", ".css") and asked and asked == fingerprint(path):
            response.headers["Cache-Control"] = YEAR
        elif path.suffix == ".woff2":
            response.headers["Cache-Control"] = FONTS
        return response
