"""Read-only slide viewer with a bounded, in-memory classroom relay."""

import asyncio
import csv
import os
import re
import secrets
import stat
import sys
import tomllib
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Annotated
from urllib.parse import urlsplit

import segno
import uvicorn
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
# A library holds slides/ and an optional library.csv. By default, the checkout.
LIBRARY = Path(os.environ.get("TESSERA_LIBRARY", ROOT))
SLIDES = LIBRARY / "slides"
if "TESSERA_LIBRARY" in os.environ and (
    not SLIDES.is_dir() or SLIDES.resolve() != SLIDES
):
    raise ValueError(
        "TESSERA_LIBRARY must be an absolute path to a library with a slides/ "
        "directory, without symlinks"
    )

ASSETS = {
    "index.html",
    "style.css",
    "viewer.js",
    "app.js",
    "capture.js",
    "state.js",
    "library.js",
    "session.js",
    "deck.js",
    "drawing.js",
    "export.js",
    "vendor/osd.js",
    "vendor/pdf-lib.js",
}
NAME = r"[A-Za-z0-9_-]{1,100}"
SLIDE = re.compile(
    rf"slides/({NAME})(?:\.(?:dzi|json)|_files/[0-9]{{1,2}}/[0-9]{{1,9}}_[0-9]{{1,9}}\.(?:jpe?g|png))"
)
PORT = os.getenv("TESSERA_PORT", "8770")
if not re.fullmatch(r"[1-9][0-9]{3,4}", PORT) or not 1024 <= int(PORT) <= 65535:
    raise ValueError("TESSERA_PORT must be an integer from 1024 to 65535")
LOCAL = f"http://127.0.0.1:{PORT}"
ORIGIN = os.getenv("TESSERA_ORIGIN", LOCAL).rstrip("/")
if ORIGIN != LOCAL and not re.fullmatch(r"https://[A-Za-z0-9.-]+(:[0-9]+)?", ORIGIN):
    raise ValueError("TESSERA_ORIGIN must be the external HTTPS origin")
KEY = os.getenv("PRESENTER_KEY") or secrets.token_urlsafe(24)
GATEWAY_SECRET = os.getenv("TESSERA_GATEWAY_SECRET", "")
if ORIGIN != LOCAL and len(GATEWAY_SECRET) < 32:
    raise ValueError("TESSERA_GATEWAY_SECRET must have at least 32 characters")


def settings(section, keys):
    values = CONFIG[section]
    if set(values) != set(keys.split()):
        raise ValueError(f"Expected these settings in [{section}]: {keys}")
    minimums = {"tile_cache_seconds": 0, "concurrency_limit": 2}
    for key, value in values.items():
        minimum = minimums.get(key, 1)
        if type(value) is not int or value < minimum:
            raise ValueError(f"{section}.{key} must be an integer >= {minimum}")
    return values


CONFIG = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
SERVER = settings(
    "server",
    "max_sessions session_seconds max_view_bytes concurrency_limit tile_cache_seconds",
)
VIEWER = settings(
    "viewer", "pollMs heartbeatMs snapshotMiB snapshotPixels pageSize imageLoaderLimit"
)
SESSION_SECONDS = SERVER["session_seconds"]
MAX_BYTES = SERVER["max_view_bytes"]
if VIEWER["pollMs"] + VIEWER["heartbeatMs"] >= SESSION_SECONDS * 1000:
    raise ValueError("Session expiry must exceed heartbeatMs plus pollMs")
rooms = {}


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


Pixel = Annotated[int, Field(ge=0, le=100_000_000)]
Stroke = Annotated[list[tuple[Pixel, Pixel]], Field(min_length=2)]


class Note(Payload):
    x: Pixel
    y: Pixel
    text: str = Field(min_length=1, max_length=2000)


class View(Payload):
    slide: str
    x: float = Field(ge=-1000, le=1000)
    y: float = Field(ge=-1000, le=1000)
    width: float = Field(gt=0, le=1000)
    height: float = Field(gt=0, le=1000)
    pins: bool
    ink: bool
    notes: list[Note] = Field(max_length=500)
    strokes: list[Stroke] = Field(max_length=1000)


def entry_stat(path, kind=stat.S_IFREG):
    try:
        info = path.lstat()
    except OSError:
        return None
    return info if stat.S_IFMT(info.st_mode) == kind else None


def published_stat(file):
    # The administrator controls the tree. Never follow links out of it.
    info = entry_stat(file)
    return info if info and file.resolve() == file else None


def file_version(info):
    """Fingerprint a real file or directory, including atomic replacements."""
    if info is None:
        return None
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size


@lru_cache(maxsize=1)
def slide_names(folder, stamp):
    """Keep the exact spelling even on case-insensitive disks."""
    with os.scandir(folder) as entries:
        return frozenset(
            entry.name[:-4]
            for entry in entries
            if entry.name.endswith(".dzi")
            and re.fullmatch(NAME, entry.name[:-4])
            and entry.is_file(follow_symlinks=False)
        )


slides_lock = Lock()


def slide_ids():
    info = entry_stat(SLIDES, stat.S_IFDIR)
    if info is None:
        return frozenset()
    with slides_lock:
        return slide_names(SLIDES, file_version(info))


def has_slide(name):
    # Recheck the descriptor itself even on a cache hit. The caller checks
    # the full parent path via the requested file or the live slide root.
    return name in slide_ids() and entry_stat(SLIDES / f"{name}.dzi") is not None


@lru_cache(maxsize=1)
def catalogue_bytes(ids, csv_stamp):
    metadata = read_catalogue() if csv_stamp else {}
    return JSONResponse(
        [{"id": name, **metadata.get(name, {})} for name in sorted(ids)]
    ).body


catalogue_lock = Lock()


def library(request):
    if SLIDES.resolve() != SLIDES:
        return JSONResponse([])
    # Only one request should build the first catalogue after a change.
    with catalogue_lock:
        ids = slide_ids()
        csv_stamp = file_version(published_stat(LIBRARY / "library.csv"))
        try:
            body = catalogue_bytes(ids, csv_stamp)
        except OSError as error:
            # Retry a transient read failure even if the CSV hasn't changed.
            print(
                f"Ignoring library.csv: {type(error).__name__}",
                file=sys.stderr,
                flush=True,
            )
            body = catalogue_bytes(ids, None)
    return Response(body, media_type="application/json")


def read_catalogue():
    """Only expose public teaching fields for the published slide IDs."""
    metadata = {}
    catalogue = LIBRARY / "library.csv"
    try:
        with catalogue.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                fields = {
                    k: (row.get(k) or "").strip()
                    for k in ("title", "organism", "organ", "stain", "category")
                }
                fields["collection"] = [
                    c.strip()
                    for c in (row.get("collections") or "").split("|")
                    if c.strip()
                ]
                metadata[(row.get("id") or "").strip()] = fields
    except (UnicodeDecodeError, csv.Error) as error:
        # A broken catalogue must not hide the slides themselves.
        print(f"Ignoring {catalogue.name}: {error}", file=sys.stderr, flush=True)
        return {}
    return metadata


def static(request):
    path = request.path_params["path"] or "index.html"
    if path in ASSETS:
        file = PUBLIC / path
    else:
        match = SLIDE.fullmatch(path)
        if not match or not has_slide(match[1]):
            raise HTTPException(404)
        file = SLIDES / path.removeprefix("slides/")
    info = published_stat(file)
    if info is None:
        raise HTTPException(404)
    mime = "application/xml" if path.endswith(".dzi") else None
    response = FileResponse(file, media_type=mime, stat_result=info)
    ttl = SERVER["tile_cache_seconds"]
    if (
        ttl
        and path.startswith("slides/")
        and path.endswith((".dzi", ".jpg", ".jpeg", ".png"))
    ):
        response.headers["Cache-Control"] = f"private, max-age={ttl}"
    return response


def can_present(request):
    if request.headers.get("origin") != ORIGIN:
        return False
    # The campus gateway supplies its own header. Local presenters enter a key.
    header, secret = (
        ("x-tessera-presenter", GATEWAY_SECRET)
        if ORIGIN != LOCAL
        else ("x-presenter", KEY)
    )
    return secrets.compare_digest(
        request.headers.get(header, "").encode(), secret.encode()
    )


class Room:
    def __init__(self):
        self.token = secrets.token_urlsafe(32)
        self.timer = None


async def read_view(request):
    """Validate a snapshot or the JSON null used to stop presenting."""
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415)
    length = request.headers.get("content-length", "")
    if not re.fullmatch("[0-9]{1,12}", length) or not 0 < int(length) <= MAX_BYTES:
        raise HTTPException(413)
    try:
        async with asyncio.timeout(5):
            data = await request.body()
        if len(data) != int(length):
            raise HTTPException(400)
        if data != b"null":
            view = View.model_validate_json(data)
            if SLIDES.resolve() != SLIDES or not has_slide(view.slide):
                raise HTTPException(422)
            if sum(map(len, view.strokes)) > 50000:
                raise HTTPException(422)
            data = view.model_dump_json().encode()
    except ValidationError:
        raise HTTPException(422) from None
    except TimeoutError:
        raise HTTPException(408) from None

    return data


async def live(request):
    code = request.path_params.get("code")
    if request.method != "POST":
        if code not in rooms:
            raise HTTPException(404)
        return Response(rooms[code].data, media_type="application/json")
    if not can_present(request):
        raise HTTPException(403)
    data = await read_view(request)

    # No awaits during ownership checks, allocation or replacement.
    creating = code is None
    if creating:
        if data == b"null":
            raise HTTPException(422)
        if len(rooms) >= SERVER["max_sessions"]:
            raise HTTPException(503)
        while code is None or code in rooms:
            code = "".join(
                secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8)
            )
        rooms[code] = Room()
    room = rooms.get(code)
    if not room:
        raise HTTPException(404)
    if not creating:
        if not secrets.compare_digest(
            room.token.encode(), request.headers.get("x-session-token", "").encode()
        ):
            raise HTTPException(403)
        room.timer.cancel()
    if data == b"null":
        del rooms[code]
    else:
        room.data = data
        room.timer = asyncio.get_running_loop().call_later(
            SESSION_SECONDS, rooms.pop, code, None
        )
    if creating:
        link = f"{ORIGIN}/?session={code}"
        qr = segno.make_qr(link, error="m").png_data_uri(scale=12)
        return JSONResponse(
            {"code": code, "token": room.token, "link": link, "qr": qr}, status_code=201
        )
    return Response(status_code=204)


app = Starlette(
    routes=[
        Route("/config.json", lambda request: JSONResponse(VIEWER)),
        Route("/library.json", library),
        Route("/live/", live, methods=["POST"]),
        Route("/live/{code}", live, methods=["GET", "POST"]),
        Route("/{path:path}", static),
    ]
)


SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'self'; form-action 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class Protect:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("Cache-Control", "private, no-store")
                headers.update(SECURITY_HEADERS)
            await send(message)

        if Headers(scope=scope).get("host") != urlsplit(ORIGIN).netloc:
            error = Response(
                f"Open {ORIGIN}/", status_code=400, media_type="text/plain"
            )
            return await error(scope, receive, send_with_headers)
        await self.app(scope, receive, send_with_headers)


app.add_middleware(Protect)

if __name__ == "__main__":
    with (ROOT / "pixi.toml").open("rb") as manifest:
        version = tomllib.load(manifest)["workspace"]["version"]
    print(f"Tessera {version} · {ORIGIN}/", flush=True)
    if ORIGIN == LOCAL and sys.stdout.isatty() and not os.getenv("PRESENTER_KEY"):
        print("Local presenter key:", KEY)
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=int(PORT),
        workers=1,  # All live rooms belong to this process.
        access_log=False,
        proxy_headers=False,
        server_header=False,
        limit_concurrency=SERVER["concurrency_limit"],
        timeout_keep_alive=5,
    )
