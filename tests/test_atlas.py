import csv
import json
import tempfile
import unittest
from collections import Counter
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx2
from PIL import Image

from tools.atlas import build


def image(fmt, width, height):
    data = BytesIO()
    Image.new("RGB", (width, height), "pink").save(data, format=fmt)
    return data.getvalue()


class AtlasTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("builtins.print"))

    def test_manifest(self):
        rows = list(build.selection())
        self.assertEqual(len({r["id"].lower() for r in rows}), 1000)
        self.assertEqual(len({r["image"] for r in rows}), 1000)
        self.assertEqual(
            Counter(r["collections"] for r in rows),
            {
                "Human Protein Atlas (HD)": 50,
                "Human Protein Atlas": 650,
                "Mouse Histology": 300,
            },
        )
        self.assertEqual(sum(bool(r["annotations"]) for r in rows), 350)
        self.assertEqual(len(list(build.selection(10))), 30)
        for row in rows:
            self.assertRegex(row["id"], r"^[A-Za-z0-9_-]{1,100}$")
            for key in ["source", "image", "annotations"]:
                if not row[key]:
                    continue
                url = urlsplit(row[key])
                self.assertEqual(url.scheme, "https")
                self.assertIn(
                    url.netloc,
                    [
                        "www.proteinatlas.org",
                        "images.proteinatlas.org",
                        "datashare.ed.ac.uk",
                        "doi.org",
                    ],
                )

    @patch("tools.atlas.build.time.sleep")
    def test_sample(self, sleep):
        rows = list(build.selection(manifest=build.SAMPLE))
        self.assertEqual(Counter(r["level"] for r in rows), {"12": 10, "14": 1})
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        slides = root / "slides"
        tile = image("JPEG", 1, 1)

        def handler(request):
            if request.url.path.endswith(".dzi"):
                return httpx2.Response(
                    200,
                    content=b'<Image xmlns="http://schemas.microsoft.com/deepzoom/2008" Format="jpg" TileSize="16384"><Size Width="43824" Height="42925"/></Image>',
                )
            return httpx2.Response(200, content=tile)

        with httpx2.Client(transport=httpx2.MockTransport(handler)) as client:
            build.run_sample(client, root)
            catalogue = root / "library.csv"
            with catalogue.open(encoding="utf-8", newline="") as file:
                self.assertEqual(
                    list(csv.DictReader(file)),
                    [{key: row[key] for key in build.FIELDS} for row in rows],
                )
            custom = "id,title\ncustom,Teaching slide\n"
            catalogue.write_text(custom)
            build.run_sample(client, root)
            self.assertEqual(catalogue.read_text(), custom)
        self.assertEqual(len(list(slides.glob("*.dzi"))), 11)
        for r in rows:
            name = r["id"]
            node = build.ET.parse(slides / (name + ".dzi")).getroot()
            expected = (10956, 10732) if name == "Normal-kidney-HD" else (2739, 2683)
            self.assertEqual(build.dimensions(node), expected)
            self.assertTrue(
                (slides / (name + "_files") / r["level"] / "0_0.jpg").is_file()
            )
            self.assertEqual(
                json.loads((slides / (name + ".json")).read_text())["credit"],
                {
                    "name": "Human Protein Atlas",
                    "url": r["source"],
                    "change": "Reduced resolution",
                    "license": {
                        "name": "CC BY 4.0",
                        "url": "https://creativecommons.org/licenses/by/4.0/",
                    },
                },
            )

    def test_sample_preserves_notes_without_descriptor(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        slides = root / "slides"
        slides.mkdir(parents=True)
        row = list(build.selection(manifest=build.SAMPLE))[-1]
        notes = slides / (row["id"] + ".json")
        notes.write_text('{"pins": []}')
        with patch.object(build, "build_rows") as download:
            with self.assertRaises(FileExistsError):
                build.run_sample(None, root)
            download.assert_not_called()
        self.assertEqual(notes.read_text(), '{"pins": []}')

    def test_mouse_scaling(self):
        text = "header\n===\n06\te\t1\tEMAPA:42\t500\t1000\tHeart"
        self.assertEqual(
            build.mouse_pins("mouse-06-e", text, (1000, 2000), (250, 500)),
            [dict(x=125, y=250, text="Heart")],
        )
        with self.assertRaises(ValueError):
            build.mouse_pins("mouse-06-e", text, (1000, 800), (250, 200))

    def test_mouse_pins_match_plate_and_image_before_validation(self):
        terms = (
            "header\n===\n"
            "15a\ti\t26\tEMAP:449\t492\t1662\tForebrain neural fold\n"
            "15a\ti\t27\tEMAP:547\t602\t976\tFirst branchial arch artery\n"
            "15b\th\t1\tEMAP:42\t100\t200\tOther image\n"
            "15b \ti \t10\tEMAP:492\t1276\t838\tNeural lumen\n"
        )
        size = (2890, 1535)
        self.assertEqual(
            build.mouse_pins("mouse-15b-i", terms, size, size),
            [{"x": 1276, "y": 838, "text": "Neural lumen"}],
        )
        self.assertEqual(build.mouse_pins("mouse-15b-d", terms, size, size), [])

    def test_bad_dictionary_response_is_not_cached(self):
        row = next(build.selection(1))
        target = Path(self.enterContext(tempfile.TemporaryDirectory())) / "annotations"
        for body in (b"<html>Unavailable</html>", b'{"url":"wrong","annotations":[1]}'):

            def handler(request):
                return httpx2.Response(
                    200, content=body, headers={"Content-Type": "text/html"}
                )

            with httpx2.Client(transport=httpx2.MockTransport(handler)) as client:
                with self.assertRaises(ValueError):
                    build.fetch(
                        client,
                        row["annotations"],
                        target,
                        dictionary_image=row["image"],
                    )
            self.assertFalse(target.exists())

    @patch("tools.atlas.build.time.sleep")
    def test_build_and_resume(self, sleep):
        hd, ihc, mouse = build.selection(1)
        tile = image("JPEG", 1, 1)
        svg = """<g><g class="annotation" type="arrow" x="0.5" y="0.1">
         <path d="M 0.25,0.125 L 0.5,0.1" marker-start="url(#marker_arrow)"/>
         <text svgjs:data="">Cell</text></g>
         <g class="annotation" type="circle" x="0.5" y="0.25"><text>Region</text></g></g>"""
        files = {
            hd[
                "image"
            ]: b'<Image TileSize="254" Format="jpg"><Size Width="128" Height="64"/></Image>',
            hd["annotations"]: json.dumps(
                dict(url=hd["image"], annotations=dict(annotations=[svg]))
            ).encode(),
            ihc["image"]: image("JPEG", 320, 160),
            mouse["image"]: image("TIFF", 400, 200),
            mouse["annotations"]: b"header\n===\n20a\te\t1\tEMAPA:42\t100\t50\tHeart",
        }
        requests = Counter()

        def handler(request):
            url = str(request.url)
            requests[url] += 1
            if url == hd["annotations"]:
                return httpx2.Response(
                    200,
                    content=files[url],
                    headers={"Content-Type": "text/html; charset=UTF-8"},
                )
            if url.endswith("/0/0_0.jpg") and requests[url] <= 4:
                return httpx2.Response(503)
            return httpx2.Response(200, content=files.get(url, tile))

        directory = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(directory)
        slides = root / "slides"
        with httpx2.Client(transport=httpx2.MockTransport(handler)) as client:
            with self.assertRaises(httpx2.HTTPStatusError):
                build.run(client, root, 1)
            self.assertFalse(list(slides.glob("*.dzi")))
            build.run(client, root, 1)
            before = requests.copy()
            build.run(client, root, 1)
            self.assertEqual(requests, before)
            (slides / "outside.dzi").touch()
            with self.assertRaises(ValueError):
                build.run(client, root, 1)
        with (root / "library.csv").open() as f:
            self.assertEqual(
                [r["id"] for r in csv.DictReader(f)],
                [r["id"] for r in (hd, ihc, mouse)],
            )
        for row in (hd, ihc, mouse):
            name = row["id"]
            self.assertTrue((slides / f"{name}_files/7/0_0.jpg").is_file())
            self.assertEqual(requests[row["image"]], 1)

        def pins(row):
            return json.loads((slides / (row["id"] + ".json")).read_text())["pins"]

        self.assertEqual(
            pins(hd), [dict(x=32, y=16, text="Cell"), dict(x=64, y=32, text="Region")]
        )
        self.assertEqual(pins(ihc), [])
        self.assertEqual(pins(mouse), [dict(x=100, y=50, text="Heart")])
        credits = [
            json.loads((slides / (r["id"] + ".json")).read_text())["credit"]
            for r in (hd, ihc, mouse)
        ]
        self.assertEqual(
            [c["name"] for c in credits],
            ["Human Protein Atlas", "Human Protein Atlas", "Kaufman Atlas"],
        )
        self.assertTrue(
            all(
                c["license"]
                == {
                    "name": "CC BY 4.0",
                    "url": "https://creativecommons.org/licenses/by/4.0/",
                }
                for c in credits
            )
        )
        self.assertEqual(credits[1]["url"], ihc["image"])
