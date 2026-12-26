"""Read-only slide viewer with a bounded, in-memory classroom relay."""

import asyncio
import csv
import os
import re
import secrets
import sys
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

import segno
import uvicorn
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
# A library holds slides/ and an optional library.csv. By default, the checkout.
LIBRARY = ROOT
if "TESSERA_LIBRARY" in os.environ:
    LIBRARY = Path(os.environ["TESSERA_LIBRARY"])
    slides = LIBRARY / "slides"
    if not slides.is_dir() or slides.resolve() != slides:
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


def published(file):
    # The administrator controls the tree. Never follow links out of it.
    return file.is_file() and file.resolve() == file


@lru_cache(maxsize=1)
def slide_names(folder, modified_ns):
    """Match exact IDs even on case-insensitive disks. Refresh on directory changes."""
    return frozenset(p.stem for p in folder.glob("*.dzi") if re.fullmatch(NAME, p.stem))


def slide_ids():
    folder = LIBRARY / "slides"
    if folder.is_symlink() or not folder.is_dir():
        return frozenset()
    return slide_names(folder, folder.stat().st_mtime_ns)


def has_slide(name):
    return name in slide_ids() and published(LIBRARY / f"slides/{name}.dzi")


def library(request):
    folder = LIBRARY / "slides"
    ids = sorted(name for name in slide_ids() if published(folder / f"{name}.dzi"))
    metadata = read_catalogue()
    return JSONResponse([{"id": name, **metadata.get(name, {})} for name in ids])


def read_catalogue():
    """Only expose public teaching fields for the published slide IDs."""
    metadata = {}
    catalogue = LIBRARY / "library.csv"
    if published(catalogue):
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
        file = LIBRARY / path
    if not published(file):
        raise HTTPException(404)
    mime = "application/xml" if path.endswith(".dzi") else None
    response = FileResponse(file, media_type=mime)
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
    # On campus only the gateway knows its secret. Locally, use the printed key.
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
    if not re.fullmatch("[0-9]{1,7}", length) or not 0 < int(length) <= MAX_BYTES:
        raise HTTPException(413)
    try:
        async with asyncio.timeout(5):
            data = await request.body()
        if len(data) != int(length):
            raise HTTPException(400)
        if data != b"null":
            view = View.model_validate_json(data)
            if not has_slide(view.slide):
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


async def protect(request, call_next):
    if request.headers.get("host") != urlsplit(ORIGIN).netloc:
        return Response(f"Open {ORIGIN}/", status_code=400, media_type="text/plain")
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "private, no-store")
    response.headers.update(
        {
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'self'; form-action 'none'",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        }
    )
    return response


app.add_middleware(BaseHTTPMiddleware, dispatch=protect)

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
