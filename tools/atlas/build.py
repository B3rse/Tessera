"""Build the sample or full teaching atlas from a fixed public manifest."""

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

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).with_name("full.csv")
SAMPLE = Path(__file__).with_name("sample.csv")
FIELDS = "id title organism organ stain category collections".split()


def selection(limit=None, manifest=MANIFEST):
    counts = Counter()
    with manifest.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            counts[row["collections"]] += 1
            if limit is None or counts[row["collections"]] <= limit:
                yield row


def credit(row):
    name = "Human Protein Atlas"
    url = row["source"]
    if row["collections"] == "Mouse Histology":
        name = "Kaufman Atlas"
        change = "Baldock et al. · Tiled image and adapted pins"
    elif row["stain"] == "IHC":
        url = row["image"]
        change = "Tiled IHC image"
    else:
        change = "Reduced resolution" if row.get("level") else "Adapted pins"
    return {
        "name": name,
        "url": url,
        "change": change,
        "license": {
            "name": "CC BY 4.0",
            "url": "https://creativecommons.org/licenses/by/4.0/",
        },
    }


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


def mouse_pins(slide_id, terms, original, size):
    pins = []
    skipped = 0
    for line in terms.splitlines()[2:]:
        if not line.strip():
            continue
        fields = line.split("\t")
        # A Kaufman terms table can cover more than one plate or image.
        if f"mouse-{fields[0].strip()}-{fields[1].strip()}" != slide_id:
            skipped += 1
            continue
        x = int(fields[4]) * size[0] / original[0]
        y = int(fields[5]) * size[1] / original[1]
        pins.append(pin(x, y, fields[6], size))
    if skipped:
        print(
            f"  {slide_id}: skipped {skipped} annotations for other slides", flush=True
        )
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


def pyramid(client, row, work, tiles, tmp):
    descriptor = work / "original.dzi"
    fetch(client, row["image"], descriptor)
    dzi = ET.parse(descriptor).getroot()
    if dzi.get("Format") != "jpg":
        raise ValueError("Expected a JPEG pyramid")
    size = dimensions(dzi)
    pins = []
    if row.get("level"):
        # A lower-resolution DZI reuses the original pyramid's lower levels.
        shift = max(0, (max(size) - 1).bit_length() - int(row["level"]))
        size = tuple(((v - 1) >> shift) + 1 for v in size)
        dzi.find("{*}Size").attrib.update(Width=str(size[0]), Height=str(size[1]))
        descriptor = tmp / "sample.dzi"
        ET.register_namespace("", "http://schemas.microsoft.com/deepzoom/2008")
        ET.ElementTree(dzi).write(descriptor, encoding="utf-8", xml_declaration=True)
    else:
        fetch(
            client,
            row["annotations"],
            work / "annotations",
            dictionary_image=row["image"],
        )
        record = json.loads((work / "annotations").read_bytes())
        if record["url"] != row["image"]:
            raise ValueError("Mismatched cached annotations")
        pins = hpa_pins(record, size)
    base = row["image"].removesuffix(".dzi") + "_files/"

    def download(path):
        dest = tiles / path
        if not dest.exists():
            time.sleep(0.25)
            fetch(client, base + path, dest)

    for level in range((max(size) - 1).bit_length() + 1):
        (tiles / str(level)).mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        paths = tile_paths(size, int(dzi.attrib["TileSize"]))
        for index, batch in enumerate(batched(paths, 250), 1):
            list(pool.map(download, batch))
            if index == 1 or index % 4 == 0:
                print(f"  {(index - 1) * 250 + len(batch)} tiles checked", flush=True)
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
            row["id"],
            (work / "annotations").read_text(encoding="utf-8"),
            original,
            size,
        )
    # A previous run may have stopped between the directory and DZI renames.
    if not tiles.exists():
        (tmp / "slide_files").rename(tiles)
    return descriptor, pins


def build(client, row, slides, cache):
    name = row["id"]
    descriptor = slides / (name + ".dzi")
    if descriptor.exists():
        return
    work = cache / name
    work.mkdir(parents=True, exist_ok=True)
    tiles = slides / (name + "_files")
    with TemporaryDirectory(dir=work) as folder:
        tmp = Path(folder)
        if row["image"].endswith(".dzi"):
            source, pins = pyramid(client, row, work, tiles, tmp)
        else:
            source, pins = convert(client, row, work, tiles, tmp)
        notes = dict(pins=pins, strokes=[], credit=credit(row))
        (slides / (name + ".json")).write_text(json.dumps(notes), encoding="utf-8")
        # A visible DZI marks the slide complete.
        ready = descriptor.with_suffix(".dzi.part")
        ready.write_bytes(source.read_bytes())
        ready.replace(descriptor)
        print(f"  {len(pins)} pins", flush=True)


def build_rows(client, rows, slides, cache):
    slides.mkdir(parents=True, exist_ok=True)
    for index, row in enumerate(rows, 1):
        print(f"{index}/{len(rows)} {row['title']}", flush=True)
        build(client, row, slides, cache)


def write_catalogue(root, rows):
    with TemporaryDirectory(dir=root) as tmp:
        catalogue = Path(tmp) / "library.csv"
        with catalogue.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        catalogue.replace(root / "library.csv")


def run(client, root, limit=None):
    rows = list(selection(limit))
    marker = root / "atlas-manifest.csv"
    if marker.is_file():
        if marker.read_bytes() != MANIFEST.read_bytes():
            raise ValueError("This directory belongs to another atlas version.")
    elif root.exists() and any(root.iterdir()):
        raise ValueError("Choose an empty directory or a matching atlas build.")
    slides = root / "slides"
    if {p.stem for p in slides.glob("*.dzi")} - {r["id"] for r in rows}:
        raise ValueError(
            "Existing slides outside selection. Use the same or a larger limit."
        )
    if not marker.exists():
        root.mkdir(parents=True, exist_ok=True)
        marker.write_bytes(MANIFEST.read_bytes())
    build_rows(client, rows, slides, root / "work")
    write_catalogue(root, rows)
    print(f"Ready: {len(rows)} slides in {root}")


def run_sample(client, root=ROOT):
    slides = root / "slides"
    rows = list(selection(manifest=SAMPLE))
    for row in rows:
        notes = slides / (row["id"] + ".json")
        if notes.exists() and not notes.with_suffix(".dzi").exists():
            raise FileExistsError(f"Move {notes} aside before downloading samples.")
    build_rows(client, rows, slides, root / ".pixi/atlas")
    catalogue = root / "library.csv"
    if not catalogue.exists() and not catalogue.is_symlink():
        write_catalogue(root, rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "edition", nargs="?", choices=("sample", "full"), default="sample"
    )
    parser.add_argument(
        "--output", type=Path, help="Full build directory (default ../atlas-full)"
    )
    parser.add_argument(
        "--per-collection", type=int, help="Limit each full collection for a trial run"
    )
    parser.add_argument(
        "--plan", action="store_true", help="Show counts without downloading"
    )
    args = parser.parse_args()
    small = args.edition == "sample"
    if small and (args.output or args.per_collection is not None):
        parser.error("--output and --per-collection apply to full builds only")
    if args.per_collection is not None and args.per_collection < 1:
        parser.error("--per-collection must be positive")
    if args.plan:
        rows = list(selection(args.per_collection, SAMPLE if small else MANIFEST))
        for collection, count in Counter(r["collections"] for r in rows).items():
            print(collection, count)
        print("Total", len(rows))
        return
    with httpx2.Client(timeout=90, follow_redirects=True) as client:
        if small:
            run_sample(client)
        else:
            run(
                client,
                (args.output or ROOT.parent / "atlas-full").resolve(),
                args.per_collection,
            )


if __name__ == "__main__":
    main()
