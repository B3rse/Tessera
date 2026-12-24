"""Build the curated pilot as a standalone Deep Zoom dataset."""

import argparse
import csv
import json
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

import httpx2
from PIL import Image

MANIFEST = Path(__file__).with_name("pilot.csv")
FIELDS = "id title organism organ stain category collections".split()


def selection(limit):
    counts = Counter()
    with MANIFEST.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            counts[row["collections"]] += 1
            if counts[row["collections"]] <= limit:
                yield row


def pin(x, y, text, size):
    width, height = size
    if not text.strip() or not (0 <= x < width and 0 <= y < height):
        raise ValueError(f"Invalid annotation: {text} ({x}, {y}) for {size}")
    return dict(x=int(x), y=int(y), text=text.strip())


def hpa_pins(record, size):
    pins = []
    for svg in record["annotations"]["annotations"]:
        # The fragments use an undeclared SVG.js metadata prefix.
        root = ET.fromstring(svg.replace("svgjs:data", "data"))
        for group in root.iter("g"):
            if group.get("class") != "annotation":
                continue
            x, y = group.get("x"), group.get("y")
            if group.get("type") == "arrow":
                # HPA puts the arrowhead at the first point, not at the label.
                path = group.find("path")
                if not path.get("marker-start"):
                    raise ValueError("Unexpected arrow direction")
                x, y = path.attrib["d"].split()[1].split(",")
            label = "".join(group.find("text").itertext())
            # OpenSeadragon uses image width as the unit on both axes.
            pins.append(pin(float(x) * size[0], float(y) * size[0], label, size))
    return pins


def mouse_pins(terms, original, size):
    pins = []
    for line in terms.splitlines()[2:]:
        if line.strip():
            fields = line.split("\t")
            x = int(fields[4]) * size[0] / original[0]
            y = int(fields[5]) * size[1] / original[1]
            pins.append(pin(x, y, fields[6], size))
    return pins


def fetch(client, url, target, *, dictionary_image=None):
    if target.is_file():
        return
    partial = target.with_name(target.name + ".part")
    for attempt in range(4):
        try:
            with client.stream("GET", url) as response:
                response.raise_for_status()
                # HPA serves dictionary JSON with a text/html content type.
                if dictionary_image:
                    data = response.read()
                    record = json.loads(data)
                    if (
                        not isinstance(record, dict)
                        or record.get("url") != dictionary_image
                        or not record.get("annotations")
                    ):
                        raise ValueError(f"Unexpected dictionary annotations at {url}")
                    partial.write_bytes(data)
                    partial.replace(target)
                    return
                if "text/html" in response.headers.get("content-type", "").lower():
                    raise ValueError(f"Expected a data file at {url}")
                with partial.open("wb") as file:
                    for chunk in response.iter_bytes():
                        file.write(chunk)
            if target.suffix == ".jpg":
                with Image.open(partial) as tile:
                    tile.load()
            partial.replace(target)
            return
        except (httpx2.HTTPError, OSError) as exc:
            if attempt == 3:
                raise
            response = getattr(exc, "response", None)
            delay = (
                response.headers.get("retry-after", "") if response is not None else ""
            )
            time.sleep(int(delay) if delay.isdigit() else 2 ** (attempt + 1))


def dimensions(dzi):
    node = dzi.find("{*}Size")
    return int(node.attrib["Width"]), int(node.attrib["Height"])


def tile_paths(size, tile):
    w, h = size
    for level in range((max(w, h) - 1).bit_length(), -1, -1):
        for x in range((w + tile - 1) // tile):
            for y in range((h + tile - 1) // tile):
                yield f"{level}/{x}_{y}.jpg"
        w, h = (w + 1) // 2, (h + 1) // 2


def download_hd(client, row, work, tiles):
    descriptor = work / "original.dzi"
    fetch(client, row["image"], descriptor)
    dzi = ET.parse(descriptor).getroot()
    fetch(
        client, row["annotations"], work / "annotations", dictionary_image=row["image"]
    )
    record = json.loads((work / "annotations").read_bytes())
    if record["url"] != row["image"] or dzi.get("Format") != "jpg":
        raise ValueError("Unexpected dictionary image")
    size = dimensions(dzi)
    pins = hpa_pins(record, size)
    base = row["image"].removesuffix(".dzi") + "_files/"

    def download(path):
        dest = tiles / path
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            time.sleep(0.25)
            fetch(client, base + path, dest)

    with ThreadPoolExecutor(4) as pool:
        paths = tile_paths(size, int(dzi.attrib["TileSize"]))
        for index, batch in enumerate(batched(paths, 250), 1):
            list(pool.map(download, batch))
            if index % 20 == 0:
                print(f"  {index * 250} tiles checked", flush=True)
    return descriptor, pins


def convert(client, row, work, tiles, tmp):
    image = work / "original"
    fetch(client, row["image"], image)
    original = tuple(
        int(subprocess.check_output(["vipsheader", "-f", key, image]))
        for key in ("width", "height")
    )
    reduced = tmp / "scaled.v"
    subprocess.run(
        [
            "vips",
            "thumbnail",
            image,
            reduced,
            "8192",
            "--size",
            "down",
            "--no-rotate",
            "--fail-on",
            "error",
        ],
        check=True,
    )
    subprocess.run(
        [
            "vips",
            "dzsave",
            reduced,
            tmp / "slide",
            "--tile-size",
            "256",
            "--overlap",
            "0",
            "--suffix",
            ".jpg[Q=88]",
            "--strip",
        ],
        check=True,
    )
    descriptor = tmp / "slide.dzi"
    size = dimensions(ET.parse(descriptor).getroot())
    pins = []
    if row["annotations"]:
        fetch(client, row["annotations"], work / "annotations")
        pins = mouse_pins(
            (work / "annotations").read_text(encoding="utf-8"), original, size
        )
    # A previous run may have stopped between the directory and DZI renames.
    if not tiles.exists():
        (tmp / "slide_files").rename(tiles)
    return descriptor, pins


def build(client, row, root):
    name = row["id"]
    slides = root / "slides"
    descriptor = slides / (name + ".dzi")
    if descriptor.exists():
        return
    work = root / "work" / name
    work.mkdir(parents=True, exist_ok=True)
    tiles = slides / (name + "_files")
    with TemporaryDirectory(dir=work) as folder:
        tmp = Path(folder)
        if row["image"].endswith(".dzi"):
            source, pins = download_hd(client, row, work, tiles)
        else:
            source, pins = convert(client, row, work, tiles, tmp)
        if row["annotations"] and not pins:
            raise ValueError(f"No pins for {name}")
        notes = dict(pins=pins, strokes=[], source=row["source"])
        (slides / (name + ".json")).write_text(json.dumps(notes), encoding="utf-8")
        # A visible DZI marks the slide complete.
        (tmp / "ready.dzi").write_bytes(source.read_bytes())
        (tmp / "ready.dzi").replace(descriptor)
        print(f"  {len(pins)} pins", flush=True)


def run(client, root, limit):
    rows = list(selection(limit))
    marker = root / "pilot-manifest.csv"
    if root.exists() and any(root.iterdir()):
        if not marker.is_file() or marker.read_bytes() != MANIFEST.read_bytes():
            raise ValueError("Choose an empty directory or a matching pilot build.")
    else:
        root.mkdir(parents=True, exist_ok=True)
        marker.write_bytes(MANIFEST.read_bytes())
    slides = root / "slides"
    slides.mkdir(exist_ok=True)
    if {p.stem for p in slides.glob("*.dzi")} - {r["id"] for r in rows}:
        raise ValueError(
            "Existing slides outside selection. Use the same or a larger limit."
        )
    for index, row in enumerate(rows, 1):
        print(f"{index}/{len(rows)} {row['title']}", flush=True)
        build(client, row, root)
    catalogue = root / "library.csv.part"
    with catalogue.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    catalogue.replace(root / "library.csv")
    print(f"Ready: {len(rows)} slides in {root}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--per-collection", type=int, choices=range(1, 11), default=10)
    args = parser.parse_args()
    root = args.output.resolve()
    with httpx2.Client(timeout=90, follow_redirects=True) as client:
        run(client, root, args.per_collection)


if __name__ == "__main__":
    main()
