"""List public teaching image candidates without downloading image pixels."""

import argparse
import csv
import json
import re
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx2

HPA = "https://www.proteinatlas.org"
CACHE = Path(__file__).resolve().parents[2] / ".pixi/atlas-inventory"
FIELDS = (
    "title category source image width height tiles annotation_groups licence".split()
)


def metadata(client, name, url):
    file = CACHE / name
    if not file.exists():
        time.sleep(0.5)
        response = client.get(url)
        response.raise_for_status()
        file.write_text(response.text)
    return file.read_text()


def dictionary(client):
    index = metadata(client, "index.html", HPA + "/learn/dictionary/normal")
    pages = re.findall(r'href="(/learn/dictionary/(?:normal|cancer)/[a-z+]+)"', index)
    for path in sorted(set(pages)):
        category, tissue = path.split("/")[-2:]
        page = metadata(client, f"{category}-{tissue}.html", HPA + path)
        for label, number in re.findall(r'href="#([^"]+)"\s+id="img_(\d+)"', page):
            if "multiplex" in label.lower():
                continue
            url = HPA + "/learn/dictionary_ajax.php?get=1&get_img=" + number
            record = json.loads(metadata(client, number + ".json", url))
            if record["type"] != "dzi":
                continue
            image = record["url"]
            if not image.startswith(
                "https://images.proteinatlas.org/dictionary_images/"
            ):
                raise ValueError(f"Unexpected image host for {number}")
            dzi = ET.fromstring(metadata(client, number + ".dzi", image))
            size = dzi.find("{*}Size")
            w, h = int(size.get("Width")), int(size.get("Height"))
            groups = (record.get("annotations") or {}).get("annotations", [])
            yield dict(
                title=label,
                category=category,
                source=HPA + path + "#" + label,
                image=image,
                width=w,
                height=h,
                tiles=tile_count(w, h, int(dzi.get("TileSize"))),
                annotation_groups=sum(
                    svg.count('class="annotation"') for svg in groups
                ),
                licence=HPA + "/about/licence",
            )


def tile_count(w, h, tile):
    total = 0
    while True:
        total += ((w + tile - 1) // tile) * ((h + tile - 1) // tile)
        if w == h == 1:
            return total
        w, h = (w + 1) // 2, (h + 1) // 2


def ihc(client, genes):
    seen = set()
    for gene in genes:
        if not re.fullmatch(r"ENSG\d{11}", gene):
            raise ValueError(f"Expected an Ensembl gene ID, got {gene}")
        url = HPA + "/" + gene
        xml = client.get(url + ".xml")
        xml.raise_for_status()
        root = ET.fromstring(xml.content)
        for assay in root.findall(".//antibody/tissueExpression[@technology='IHC']"):
            category = assay.get("assayType")
            if category not in ("tissue", "cancer"):
                continue
            for data in assay.findall("data"):
                for image in data.iterfind(
                    ".//assayImage/image[@imageType='sampleImage']/imageUrl"
                ):
                    if not image.text or image.text in seen:
                        continue
                    seen.add(image.text)
                    yield dict(
                        title=f"{root.findtext('entry/name')} - {data.findtext('tissue')}",
                        category=category,
                        source=url,
                        image=image.text,
                        licence=HPA + "/about/licence",
                    )
        time.sleep(0.5)


def mouse(client):
    url = "https://api.datacite.org/dois?" + str(
        httpx2.QueryParams(
            {
                "query": 'titles.title:"eHistology Kaufman Atlas Plate"',
                "prefix": "10.7488",
                "page[size]": 1000,
            }
        )
    )
    result = json.loads(metadata(client, "mouse.json", url))
    records = list(result["data"])
    for page in range(2, result["meta"]["totalPages"] + 1):
        more = metadata(client, f"mouse-{page}.json", url + f"&page[number]={page}")
        records.extend(json.loads(more)["data"])
    if len({item["id"] for item in records}) != result["meta"]["total"]:
        raise ValueError("Incomplete DataCite response")
    for item in sorted(records, key=lambda row: row["id"]):
        attrs = item["attributes"]
        title = attrs["titles"][0]["title"]
        if re.match(r"eHistology Kaufman Atlas Plate [0-9]", title):
            yield dict(
                title=title,
                category="development",
                source="https://doi.org/" + item["id"],
                licence=" | ".join(r["rights"] for r in attrs["rightsList"]),
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=["dictionary", "ihc", "mouse"])
    parser.add_argument("--genes", nargs="+", default=["ENSG00000111640"])
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    with httpx2.Client(timeout=60, follow_redirects=True) as client:
        for name, rows in [
            ("dictionary", dictionary(client)),
            ("ihc", ihc(client, args.genes)),
            ("mouse", mouse(client)),
        ]:
            if args.source and args.source != name:
                continue
            records = list(rows)
            if not records:
                raise ValueError(f"No {name} records. Check source format.")
            output = CACHE / f"{name}.csv"
            with output.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=FIELDS)
                writer.writeheader()
                writer.writerows(records)
            print(f"{output}: {len(records)} candidates", flush=True)


if __name__ == "__main__":
    main()
