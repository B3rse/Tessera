import csv
import json
import tempfile
import unittest
from collections import Counter
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import httpx2
from PIL import Image

from tools.atlas import pilot


def image(fmt, width, height):
    data = BytesIO()
    Image.new("RGB", (width, height), "pink").save(data, format=fmt)
    return data.getvalue()


class PilotTests(unittest.TestCase):
    def test_manifest(self):
        rows = list(pilot.selection(10))
        self.assertEqual(len({r["id"] for r in rows}), 30)
        self.assertEqual(len({r["image"] for r in rows}), 30)
        self.assertEqual(
            sorted(Counter(r["collections"] for r in rows).values()), [10] * 3
        )
        self.assertEqual(sum(bool(r["annotations"]) for r in rows), 20)

    def test_mouse_scaling(self):
        text = "header\n===\n06\te\t1\tEMAPA:42\t500\t1000\tHeart"
        self.assertEqual(
            pilot.mouse_pins(text, (1000, 2000), (250, 500)),
            [dict(x=125, y=250, text="Heart")],
        )
        with self.assertRaises(ValueError):
            pilot.mouse_pins(text, (1000, 800), (250, 200))

    def test_bad_dictionary_response_is_not_cached(self):
        row = next(pilot.selection(1))
        target = Path(self.enterContext(tempfile.TemporaryDirectory())) / "annotations"
        for body in (b"<html>Unavailable</html>", b'{"url":"wrong","annotations":[1]}'):

            def handler(request):
                return httpx2.Response(
                    200, content=body, headers={"Content-Type": "text/html"}
                )

            with httpx2.Client(transport=httpx2.MockTransport(handler)) as client:
                with self.assertRaises(ValueError):
                    pilot.fetch(
                        client,
                        row["annotations"],
                        target,
                        dictionary_image=row["image"],
                    )
            self.assertFalse(target.exists())

    @patch("tools.atlas.pilot.time.sleep")
    def test_build_and_resume(self, sleep):
        hd, ihc, mouse = pilot.selection(1)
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
            mouse["annotations"]: b"header\n===\n06\te\t1\tEMAPA:42\t100\t50\tHeart",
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
                pilot.run(client, root, 1)
            self.assertFalse(list(slides.glob("*.dzi")))
            pilot.run(client, root, 1)
            before = requests.copy()
            pilot.run(client, root, 1)
            self.assertEqual(requests, before)
            (slides / "outside.dzi").touch()
            with self.assertRaises(ValueError):
                pilot.run(client, root, 1)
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
