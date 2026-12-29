import os
import runpy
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

SECRET = "gateway-secret-for-tests-0123456789"


class Startup(unittest.TestCase):
    def launch(self, **env):
        with (
            patch.dict(os.environ, env, clear=True),
            patch("uvicorn.run") as run,
            patch("builtins.print"),
        ):
            module = runpy.run_path(server.__file__, run_name="__main__")
        return module, run.call_args.kwargs

    def test_port_and_worker(self):
        module, options = self.launch(WEB_CONCURRENCY="4")
        self.assertEqual(options["workers"], 1)
        self.assertEqual(options["host"], "127.0.0.1")
        self.assertEqual(options["port"], 8770)
        self.assertEqual(
            options["limit_concurrency"], module["SERVER"]["concurrency_limit"]
        )
        module, options = self.launch(TESSERA_PORT="8771")
        self.assertEqual(options["port"], 8771)
        self.assertEqual(module["ORIGIN"], "http://127.0.0.1:8771")
        module, options = self.launch(
            TESSERA_PORT="8772",
            TESSERA_ORIGIN="https://slides.example.edu",
            TESSERA_GATEWAY_SECRET=SECRET,
        )
        self.assertEqual(options["port"], 8772)
        self.assertEqual(module["ORIGIN"], "https://slides.example.edu")

    def test_campus_requires_gateway_secret(self):
        for secret in (None, "", "1", "x" * 31):
            env = {"TESSERA_ORIGIN": "https://slides.example.edu"}
            if secret is not None:
                env["TESSERA_GATEWAY_SECRET"] = secret
            with (
                self.subTest(secret=secret),
                self.assertRaisesRegex(ValueError, "TESSERA_GATEWAY_SECRET"),
            ):
                self.launch(**env)

    def test_library_path(self):
        module, _ = self.launch()
        self.assertEqual(module["LIBRARY"], module["ROOT"])
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        for path in ("", "relative", str(root)):
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(ValueError, "TESSERA_LIBRARY"),
            ):
                self.launch(TESSERA_LIBRARY=path)
        (root / "slides").mkdir()
        module, _ = self.launch(TESSERA_LIBRARY=str(root))
        self.assertEqual(module["LIBRARY"], root)
        alias = root / "alias"
        alias.symlink_to(root)
        with self.assertRaisesRegex(ValueError, "TESSERA_LIBRARY"):
            self.launch(TESSERA_LIBRARY=str(alias))
        alias.unlink()
        alias.mkdir()
        (alias / "slides").symlink_to(root / "slides")
        with self.assertRaisesRegex(ValueError, "TESSERA_LIBRARY"):
            self.launch(TESSERA_LIBRARY=str(alias))

    def test_external_library_skips_demo(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        script = root / "tools/generate_demo.py"
        script.parent.mkdir()
        script.write_bytes(Path("tools/generate_demo.py").read_bytes())
        with (
            patch.dict(os.environ, {"TESSERA_LIBRARY": str(root)}, clear=True),
            patch("sys.argv", [str(script), "--if-empty"]),
            self.assertRaises(SystemExit) as exit_status,
        ):
            runpy.run_path(str(script))
        self.assertEqual(exit_status.exception.code, 0)
        self.assertFalse((root / "slides").exists())

    def test_bad_port(self):
        for port in ("0", "80", "1023", "08770", "65536", "-2", "abc", ""):
            with (
                self.subTest(port=port),
                self.assertRaisesRegex(ValueError, "TESSERA_PORT"),
            ):
                self.launch(TESSERA_PORT=port)

    def test_limits(self):
        for key, value in (
            ("concurrency_limit", 1),
            ("tile_cache_seconds", -1),
            ("tile_cache_seconds", False),
            ("imageLoaderLimit", 0),
        ):
            section = "viewer" if key == "imageLoaderLimit" else "server"
            with (
                self.subTest(key=key),
                patch.dict(server.CONFIG, {section: {key: value}}),
            ):
                with self.assertRaisesRegex(ValueError, key):
                    server.settings(section, key)


class Classroom(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        # The temporary directory plays the checkout: app files and the library.
        self.root = Path(directory.name).resolve()
        (self.root / "public").mkdir()
        self.enterContext(patch.object(server, "PUBLIC", self.root / "public"))
        self.enterContext(patch.object(server, "LIBRARY", self.root))
        self.enterContext(patch.object(server, "ORIGIN", server.LOCAL))
        self.enterContext(patch.object(server, "rooms", {}))
        self.enterContext(patch.dict(server.SERVER, tile_cache_seconds=0))
        self.slides = self.root / "slides"
        self.enterContext(patch.object(server, "SLIDES", self.slides))
        self.slides.mkdir()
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
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertIn("frame-ancestors", response.headers["content-security-policy"])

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

    def test_optional_private_tile_cache(self):
        server.SERVER["tile_cache_seconds"] = 3600
        level = self.slides / "a_files" / "0"
        level.mkdir(parents=True)
        for ext in ("jpg", "jpeg", "png"):
            (level / f"0_0.{ext}").touch()
        for path in (
            "a.dzi",
            "a_files/0/0_0.jpg",
            "a_files/0/0_0.jpeg",
            "a_files/0/0_0.png",
        ):
            response = self.client.get("/slides/" + path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "private, max-age=3600")

        (server.PUBLIC / "index.html").touch()
        room = self.client.post("/live/", json=VIEW, headers=self.headers)
        self.assertIn("no-store", room.headers["cache-control"])
        for path in (
            "/",
            "/slides/a.json",
            "/config.json",
            "/library.json",
            "/live/" + room.json()["code"],
            "/slides/missing.dzi",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "no-store", self.client.get(path).headers["cache-control"]
                )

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

    def test_catalogue_cache_refreshes(self):
        csv = self.root / "library.csv"
        csv.write_text("id,title\na,First\n")
        with patch.object(
            server, "read_catalogue", wraps=server.read_catalogue
        ) as read:
            first = self.client.get("/library.json")
            self.assertEqual(self.client.get("/library.json").content, first.content)
            read.assert_called_once()
        self.assertEqual(first.json()[0]["title"], "First")

        # A publisher can replace the CSV with the same size and timestamp.
        tmp = self.root / "new.csv"
        tmp.write_text("id,title\na,Other\n")
        os.utime(tmp, ns=(csv.stat().st_atime_ns, csv.stat().st_mtime_ns))
        tmp.replace(csv)
        self.assertEqual(self.client.get("/library.json").json()[0]["title"], "Other")
        csv.unlink()
        (self.slides / "c.dzi").touch()
        (self.slides / "b.dzi").unlink()
        self.assertEqual(
            self.client.get("/library.json").json(), [{"id": "a"}, {"id": "c"}]
        )

    def test_cached_id_cannot_publish_linked_descriptor(self):
        level = self.slides / "a_files" / "0"
        level.mkdir(parents=True)
        (level / "0_0.jpg").touch()
        self.assertEqual(self.client.get("/slides/a_files/0/0_0.jpg").status_code, 200)
        descriptor = self.slides / "a.dzi"
        descriptor.unlink()
        descriptor.symlink_to(self.slides / "b.dzi")
        # Even if the filesystem still reports the old directory stamp.
        with patch.object(server, "slide_ids", return_value={"a", "b"}):
            for path in ("a.dzi", "a.json", "a_files/0/0_0.jpg"):
                self.assertEqual(self.client.get("/slides/" + path).status_code, 404)
            self.assertEqual(
                self.client.post("/live/", json=VIEW, headers=self.headers).status_code,
                422,
            )
        self.assertEqual(self.client.get("/library.json").json(), [{"id": "b"}])

    def test_external_library(self):
        root = self.root / "shared"
        self.enterContext(patch.object(server, "LIBRARY", root))
        slides = root / "slides"
        self.enterContext(patch.object(server, "SLIDES", slides))
        level = slides / "c_files" / "0"
        level.mkdir(parents=True)
        (level / "0_0.jpg").write_bytes(b"tile")
        (slides / "c.dzi").write_text("descriptor")
        (slides / "c.json").write_text("{}")
        (server.PUBLIC / "index.html").write_text("viewer")
        (root / "index.html").write_text("private")
        (self.root / "library.csv").write_text("id,title\nc,Local\n")
        self.assertEqual(self.client.get("/library.json").json(), [{"id": "c"}])
        csv = root / "library.csv"
        csv.write_text("id,title,private\nc,Shared,hidden\n")
        (row,) = self.client.get("/library.json").json()
        self.assertEqual(row["title"], "Shared")
        self.assertNotIn("private", row)
        self.assertEqual(self.client.get("/").text, "viewer")
        self.assertEqual(self.client.get("/slides/c.dzi").text, "descriptor")
        self.assertEqual(self.client.get("/slides/c.json").json(), {})
        self.assertEqual(self.client.get("/slides/c_files/0/0_0.jpg").content, b"tile")
        for slide, status in (("a", 422), ("c", 201)):
            response = self.client.post(
                "/live/", json={**VIEW, "slide": slide}, headers=self.headers
            )
            self.assertEqual(response.status_code, status)
        csv.unlink()
        csv.symlink_to(self.root / "library.csv")
        self.assertEqual(self.client.get("/library.json").json(), [{"id": "c"}])
        (slides / "c_files" / "1").symlink_to(level)
        (slides / "link.dzi").symlink_to(self.slides / "a.dzi")
        for path in (
            "library.csv",
            "slides/a.dzi",
            "slides/link.dzi",
            "slides/c_files/1/0_0.jpg",
        ):
            self.assertEqual(self.client.get("/" + path).status_code, 404)

    def test_catalogue(self):
        csv = server.LIBRARY / "library.csv"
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

    def test_broken_catalogue_keeps_slides(self):
        csv = server.LIBRARY / "library.csv"
        for content in (
            "id,title\na,Coração\n".encode("cp1252"),  # Saved in a legacy encoding.
            # An unclosed quote turns the rest of a long file into one field.
            b'id,title\na,"Example\n' + b"b,Other\n" * 20000,
        ):
            with self.subTest(content=content):
                csv.write_bytes(content)
                with patch("sys.stderr") as stderr:
                    response = self.client.get("/library.json")
                self.assertEqual(response.json(), [{"id": "a"}, {"id": "b"}])
                self.assertIn("library.csv", str(stderr.write.call_args_list))

    def test_catalogue_recovers_after_temporary_read_error(self):
        csv = self.root / "library.csv"
        csv.write_text("id,title\na,Kidney\n")
        error = PermissionError(13, "Permission denied", str(csv))
        with (
            patch.object(Path, "open", side_effect=error),
            patch("sys.stderr") as stderr,
        ):
            response = self.client.get("/library.json")
        self.assertEqual(response.json(), [{"id": "a"}, {"id": "b"}])
        warning = str(stderr.write.call_args_list)
        self.assertIn("library.csv", warning)
        self.assertNotIn(str(self.root), warning)
        # No file changes between requests.
        self.assertEqual(self.client.get("/library.json").json()[0]["title"], "Kidney")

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
        with (
            patch.object(server, "ORIGIN", origin),
            patch.object(server, "GATEWAY_SECRET", SECRET),
            TestClient(server.app, base_url=origin) as client,
        ):
            headers = {"Origin": origin}
            self.assertEqual(client.get("/library.json").status_code, 200)
            local = {**headers, "X-Presenter": server.KEY}
            self.assertEqual(
                client.post("/live/", json=VIEW, headers=local).status_code, 403
            )
            # A forged or guessed header must not grant presenting.
            for forged in (None, "1", SECRET[:-1], SECRET + "x", server.KEY):
                if forged is not None:
                    headers["X-Tessera-Presenter"] = forged
                with self.subTest(forged=forged):
                    self.assertEqual(
                        client.post("/live/", json=VIEW, headers=headers).status_code,
                        403,
                    )
            headers["X-Tessera-Presenter"] = SECRET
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
