"""One-time, offline-after-import teaching samples from the Human Protein Atlas."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx2
from PIL import Image

# Normal tissue dictionary, CC BY 4.0. Use original tiles through the requested level.
BASE = "https://images.proteinatlas.org/dictionary_images/"
SLIDES = Path("public/slides")
CACHE = Path(".pixi/atlas")
SOURCES = {
    "Normal-colon": ("colon", "fileup5e9f0102597ae655481068"),
    "Normal-kidney": ("kidney", "fileup5f9fe9fbd8ca4499343163"),
    "Normal-liver": ("liver", "fileup5eb56adb412e1847438951"),
    "Normal-lung": ("lung", "fileup5e998cc3050ef333190901"),
    "Normal-pancreas": ("pancreas", "fileup5eb986535b8a5956243229"),
    "Normal-anal-skin": ("skin", "fileup5ecd108688b6c993471583"),
    "Normal-spleen": ("spleen", "fileup5ebacb77d891a050777989"),
    "Normal-stomach": ("stomach", "fileup5e999bb7de2ed268599831"),
    "Normal-testis": ("testis", "fileup5f06fc18edb78237925031"),
    "Normal-thyroid-gland": ("thyroid+gland", "fileup5ebbf958005df256832693"),
}


def fetch(client, url, target):
    if target.is_file():
        return
    for attempt in range(4):
        try:
            response = client.get(url)
            response.raise_for_status()
            if target.suffix == ".jpg":
                with Image.open(BytesIO(response.content)) as tile:
                    tile.load()
            partial = target.with_suffix(".part")
            partial.write_bytes(response.content)
            partial.replace(target)
            return
        except (httpx2.HTTPError, OSError):
            if attempt == 3:
                raise
            time.sleep(2**attempt)


def install(name, tissue, source, client, pool, max_level=12):
    descriptor = SLIDES / (name + ".dzi")
    if descriptor.exists():
        return
    notes = SLIDES / (name + ".json")
    destination = SLIDES / (name + "_files")
    for path in (notes, destination):
        if path.exists():
            raise FileExistsError(path)
    print(name, flush=True)
    metadata = CACHE / (source + ".dzi")
    fetch(client, BASE + metadata.name, metadata)
    image = ET.parse(metadata).getroot()
    size = image[0]
    w, h = (int(size.get(k)) for k in ("Width", "Height"))
    shift = (max(w, h) - 1).bit_length() - max_level
    if shift < 0 or image.get("Format") != "jpg" or image.get("TileSize") != "254":
        raise ValueError("Unexpected pyramid format")
    w, h = (((n - 1) >> shift) + 1 for n in (w, h))
    size.attrib.update(Width=str(w), Height=str(h))
    tiles = CACHE / (name + "_files")
    jobs = []
    for level in range(max_level + 1):
        folder = tiles / str(level)
        folder.mkdir(parents=True, exist_ok=True)
        for x in range(((w - 1) >> (max_level - level)) // 254 + 1):
            for y in range(((h - 1) >> (max_level - level)) // 254 + 1):
                file = folder / f"{x}_{y}.jpg"
                url = f"{BASE}{source}_files/{level}/{file.name}"
                jobs.append(pool.submit(fetch, client, url, file))
    for job in jobs:
        job.result()
    print(f"{w} × {h}, {len(jobs)} tiles", flush=True)
    tiles.rename(destination)
    notes.write_text(json.dumps(dict(pins=[], strokes=[], atlas=tissue)))
    ET.register_namespace("", "http://schemas.microsoft.com/deepzoom/2008")
    ET.ElementTree(image).write(descriptor, encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--kidney-hd",
        action="store_true",
        help="Download only the higher resolution kidney.",
    )
    args = parser.parse_args()
    SLIDES.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    with httpx2.Client(timeout=20) as client, ThreadPoolExecutor(4) as pool:
        if args.kidney_hd:
            install(
                "Normal-kidney-HD",
                *SOURCES["Normal-kidney"],
                client,
                pool,
                max_level=14,
            )
        else:
            for name, (tissue, source) in SOURCES.items():
                install(name, tissue, source, client, pool)

    # Keep any edited demo notes intact. Only retire our own sample.
    demo = SLIDES / "demo.dzi"
    if (
        demo.is_file()
        and 'Width="8192" Height="6144"' in demo.read_text()
        and (SLIDES / "demo.json").is_file()
        and (SLIDES / "demo.json").read_bytes()
        == Path(__file__).with_name("demo.json").read_bytes()
    ):
        backup = CACHE / "synthetic"
        backup.mkdir(exist_ok=True)
        for filename in ("demo.dzi", "demo.json", "demo_files"):
            src = SLIDES / filename
            if src.exists() and not (backup / filename).exists():
                src.rename(backup / filename)
