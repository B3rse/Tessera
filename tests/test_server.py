import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

import server


VIEW = dict(
    slide="a",
    x=-0.1,
    y=0,
    width=1,
    height=0.8,
    pins=True,
    ink=True,
    notes=[dict(x=100, y=200, text="Region")],
    strokes=[[[1, 2], [3, 4]]],
)


class Classroom(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name).resolve() / "public"
        self.enterContext(patch.object(server, "PUBLIC", root))
        self.enterContext(patch.object(server, "ORIGIN", server.LOCAL))
        self.enterContext(patch.object(server, "rooms", {}))
        self.slides = root / "slides"
        self.slides.mkdir(parents=True)
        for name in ("a.dzi", "b.dzi", "a.json", "private.svs"):
            (self.slides / name).touch()
        self.client = self.enterContext(TestClient(server.app, base_url=server.LOCAL))
        self.headers = {"Origin": server.LOCAL, "X-Presenter": server.KEY}

    def test_config(self):
        self.assertEqual(self.client.get("/config.json").json(), server.VIEWER)
        self.assertEqual(self.client.get("/config.toml").status_code, 404)
        with patch.dict(server.CONFIG, viewer={"pollMs": 0}):
            with self.assertRaises(ValueError):
                server.settings("viewer", "pollMs")

    def test_wrong_host(self):
        response = self.client.get("/", headers={"host": "localhost:8770"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.text, f"Open {server.LOCAL}/")

    def test_tiles(self):
        level = self.slides / "a_files" / "0"
        level.mkdir(parents=True)
        for name in ("0_0.jpg", "0_0.svg"):
            (level / name).write_bytes(b"tile")
        response = self.client.get("/slides/a_files/0/0_0.jpg")
        self.assertEqual(response.content, b"tile")
        self.assertIn("no-store", response.headers["cache-control"])
        # Encode dot segments so the HTTP client sends them to the application.
        for path in ("a_files/%2e%2e/a.dzi", "a_files/0/0_0.svg", "A.dzi"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get("/slides/" + path).status_code, 404)

    def test_library(self):
        (self.slides / "link.dzi").symlink_to(self.slides / "a.dzi")
        self.assertEqual(
            self.client.get("/library.json").json(), [{"id": "a"}, {"id": "b"}]
        )
        for name in ("private.svs", "link.dzi", ""):
            self.assertEqual(self.client.get("/slides/" + name).status_code, 404)
        for name in ("a.dzi", "a.json"):
            response = self.client.get("/slides/" + name)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["x-content-type-options"], "nosniff")
            self.assertIn("no-store", response.headers["cache-control"])
            self.assertIn(
                "frame-ancestors", response.headers["content-security-policy"]
            )

    def test_catalogue(self):
        csv = server.PUBLIC.parent / "library.csv"
        example = server.PUBLIC.parent / "library.example.csv"
        example.write_text("id,title\na,Example\n")
        self.assertEqual(server.read_catalogue()["a"]["title"], "Example")
        self.assertEqual(self.client.get("/library.example.csv").status_code, 404)
        csv.write_text(
            'id,title,collections,private\na,"Kidney, normal",A | B,hidden\nc,Missing,C,hidden\n',
            encoding="utf-8-sig",
        )
        rows = self.client.get("/library.json").json()
        self.assertEqual([row["id"] for row in rows], ["a", "b"])
        self.assertEqual(rows[0]["collection"], ["A", "B"])
        self.assertEqual(rows[0]["title"], "Kidney, normal")
        self.assertNotIn("private", rows[0])
        self.assertEqual(self.client.get("/library.csv").status_code, 404)
        self.assertEqual(rows[0]["organism"], "")

    def test_read_only(self):
        for method in ("POST", "PUT", "DELETE"):
            r = self.client.request(
                method, "/slides/a.json", content=b"change", headers=self.headers
            )
            self.assertEqual(r.status_code, 405)
        self.assertEqual((self.slides / "a.json").read_bytes(), b"")

    def test_local_session(self):
        for headers in ({}, {"Origin": server.LOCAL}, {"X-Presenter": server.KEY}):
            self.assertEqual(
                self.client.post("/live/", json=VIEW, headers=headers).status_code, 403
            )
        first, second = [
            self.client.post("/live/", json=VIEW, headers=self.headers).json()
            for _ in range(2)
        ]
        self.assertNotEqual(first["code"], second["code"])
        a, b = ["/live/" + r["code"] for r in (first, second)]
        for token, status in [("", 403), (second["token"], 403), (first["token"], 204)]:
            result = self.client.post(
                a,
                json={**VIEW, "slide": "b"},
                headers={**self.headers, "X-Session-Token": token},
            )
            self.assertEqual(result.status_code, status)
        self.assertEqual(self.client.get(a).json(), {**VIEW, "slide": "b"})
        self.assertEqual(self.client.get(b).json(), VIEW)
        self.client.post(
            a,
            content=b"null",
            headers={
                **self.headers,
                "Content-Type": "application/json",
                "X-Session-Token": first["token"],
            },
        )
        self.assertEqual(self.client.get(a).status_code, 404)
        self.assertEqual(self.client.get(b).json(), VIEW)

    def test_expiry(self):
        with patch.object(server, "SESSION_SECONDS", 0.1):
            code = self.client.post("/live/", json=VIEW, headers=self.headers).json()[
                "code"
            ]
        time.sleep(0.25)
        self.assertEqual(self.client.get("/live/" + code).status_code, 404)
        self.assertNotIn(code, server.rooms)

    def test_gateway(self):
        origin = "https://teaching.example.edu"
        with patch.object(server, "ORIGIN", origin), TestClient(
            server.app, base_url=origin
        ) as client:
            headers = {"Origin": origin}
            self.assertEqual(client.get("/library.json").status_code, 200)
            self.assertEqual(
                client.post("/live/", json=VIEW, headers=headers).status_code, 403
            )
            headers["X-Tessera-Presenter"] = "1"
            response = client.post("/live/", json=VIEW, headers=headers)
            self.assertEqual(response.status_code, 201)
            session = response.json()
            self.assertEqual(session["link"], f"{origin}/?session={session['code']}")
            self.assertTrue(session["qr"].startswith("data:image/png;base64,"))
            shared = client.get("/live/" + session["code"]).json()
            self.assertEqual(shared, VIEW)

    def test_validation(self):
        for change in (
            dict(comment="private"),
            dict(slide="missing"),
            dict(width=0),
            dict(notes=[{}]),
            dict(strokes=[[[1, 2]]]),
        ):
            response = self.client.post(
                "/live/", json={**VIEW, **change}, headers=self.headers
            )
            self.assertEqual(response.status_code, 422)
        response = self.client.post(
            "/live/", json="a" * server.MAX_BYTES, headers=self.headers
        )
        self.assertEqual(response.status_code, 413)
        self.assertFalse(server.rooms)
