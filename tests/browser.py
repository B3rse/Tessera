"""Run with pixi run -e browser browser-test. No teaching data required."""

import base64
import json
import secrets
import shutil
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

import uvicorn
from PIL import Image
from playwright.sync_api import expect, sync_playwright

import server


def sample_library(root):
    public = root / "public"
    for asset in server.ASSETS:
        target = public / asset
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(server.PUBLIC / asset, target)
    (root / "library.csv").write_text(
        "id,organism,organ,collections\n"
        "Kidney,Human,Kidney,Teaching set|Human atlas\n"
        "Liver,Mouse,Liver,Teaching set\n"
    )
    slides = root / "slides"
    slides.mkdir()
    for name in ("Kidney", "Liver"):
        (slides / f"{name}.dzi").write_text(
            '<Image xmlns="http://schemas.microsoft.com/deepzoom/2008" '
            'TileSize="256" Overlap="0" Format="jpg">'
            '<Size Width="128" Height="128"/></Image>'
        )
        for level in range(8):
            folder = slides / f"{name}_files" / str(level)
            folder.mkdir(parents=True)
            Image.new("RGB", (2**level, 2**level), "pink").save(folder / "0_0.jpg")
    return root


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        server.LIBRARY = sample_library(Path(temp.name).resolve())
        server.PUBLIC = server.LIBRARY / "public"
        server.SLIDES = server.LIBRARY / "slides"
        server.KEY = secrets.token_urlsafe()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        server.LOCAL = server.ORIGIN = f"http://127.0.0.1:{sock.getsockname()[1]}"
        app = uvicorn.Server(uvicorn.Config(server.app, log_level="warning"))
        thread = threading.Thread(target=app.run, kwargs={"sockets": [sock]})
        thread.start()
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(setattr, app, "should_exit", True)
        pw = cls.enterClassContext(sync_playwright())
        channel = None if Path(pw.chromium.executable_path).exists() else "chrome"
        cls.browser = pw.chromium.launch(channel=channel)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.errors = []

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def new_page(self):
        page = self.browser.new_page(viewport={"width": 1440, "height": 960})
        page.set_default_timeout(5000)
        self.addCleanup(page.close)
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        return page

    def open_viewer(self, query=""):
        page = self.new_page()
        page.goto(server.ORIGIN + "/" + query)
        expect(page.locator("#pdf")).to_be_enabled()
        return page

    def test_config_error_and_recovery(self):
        page = self.new_page()
        page.route("**/config.json", lambda route: route.fulfill(status=503), times=1)
        page.goto(server.ORIGIN)
        expect(page.locator("#status")).to_contain_text("Cannot load configuration")
        page.reload()
        expect(page.locator("#pdf")).to_be_enabled()

    def test_tile_retry(self):
        page = self.new_page()
        tile = "/slides/Kidney_files/7/0_0.jpg"
        # The navigator can request the same tile as the main viewer.
        attempts = []

        def outage(route):
            attempts.append(time.monotonic())
            if attempts[-1] - attempts[0] < 0.5:
                route.fulfill(status=503)
            else:
                route.continue_()

        page.route("**" + tile, outage)
        with page.expect_response(lambda r: r.url.endswith(tile) and r.status == 200):
            page.goto(server.ORIGIN)
        expect(page.locator("#pdf")).to_be_enabled()

    def test_snapshot_eviction(self):
        page = self.new_page()
        page.route(
            "**/config.json",
            lambda route: route.fulfill(
                json={**server.VIEWER, "snapshotMiB": 1, "imageLoaderLimit": 2}
            ),
        )
        page.goto(server.ORIGIN)
        expect(page.locator("#pdf")).to_be_enabled()
        self.assertEqual(
            page.evaluate(
                "async () => (await import('/state.js')).v.imageLoader.jobLimit"
            ),
            2,
        )
        # Pad each JPEG so exactly one fits, regardless of browser compression.
        page.evaluate(
            """() => {
            const original = HTMLCanvasElement.prototype.toBlob;
            HTMLCanvasElement.prototype.toBlob = function(done, type, quality) {
                original.call(this, blob => done(new Blob(
                    [blob, new Uint8Array(600 * 1024)], {type}
                )), type, quality);
            };
        }"""
        )
        for slide in ("Kidney", "Liver"):
            expect(page.locator("#title")).to_have_text(slide)
            page.wait_for_function(
                """async () => {
                const {active} = await import('/state.js');
                return active.ready && active.item.getFullyLoaded();
            }"""
            )
            page.click("#saveSlide")
            page.wait_for_function(
                """async id => {
                const {snapshots} = await import('/deck.js');
                const {deck} = await import('/state.js');
                return snapshots.size === 1 && snapshots.get(deck.drafts.get(id))?.size > 0;
            }""",
                arg=slide,
            )
            if slide == "Kidney":
                page.click("#next")
        expect(page.locator("#setCount")).to_have_text("2")
        # Export reconstructs the evicted view without losing its saved record.
        page.once("dialog", lambda dialog: dialog.accept())
        with page.expect_request("**/Kidney.dzi"), page.expect_download() as event:
            page.click("#allPdf")
        page.once("dialog", lambda dialog: dialog.accept())
        self.assertEqual(event.value.suggested_filename, "Tessera-session.pdf")
        page.click("#clearSet")
        self.assertEqual(
            page.evaluate("async () => (await import('/deck.js')).snapshots.size"), 0
        )

    def test_obsolete_collection_first_result(self):
        page = self.new_page()
        page.goto(server.ORIGIN + "/?collection=obsolete")
        expect(page.locator("#library")).to_be_visible()
        page.locator(".specimen").first.click()
        expect(page.locator("#pdf")).to_be_enabled()
        expect(page.locator("#present")).to_be_visible()
        expect(page.locator("#position")).to_have_text("1 / 2")
        self.assertNotIn("collection=", page.url)

    def test_failed_slide_navigation(self):
        page = self.open_viewer()
        page.fill("#comment", "Keep this draft")
        page.route("**/Liver.dzi", lambda route: route.fulfill(status=404), times=1)
        page.click("#next")
        expect(page.locator("#status")).to_contain_text("Cannot open slide")
        expect(page.locator("#pdf")).to_be_disabled()
        page.click("#previous")
        expect(page.locator("#pdf")).to_be_enabled()
        expect(page.locator("#comment")).to_have_value("Keep this draft")
        page.click("#next")
        expect(page.locator("#pdf")).to_be_enabled()
        expect(page.locator("#title")).to_have_text("Liver")

    def test_failed_initial_slide_retry(self):
        page = self.new_page()
        page.route("**/Kidney.dzi", lambda route: route.fulfill(status=404), times=1)
        page.goto(server.ORIGIN)
        expect(page.locator("#status")).to_contain_text("Cannot open slide")
        page.click("#browse")
        page.locator(".specimen").first.click()
        expect(page.locator("#pdf")).to_be_enabled()
        expect(page.locator("#title")).to_have_text("Kidney")

    def test_library_filters(self):
        page = self.open_viewer("?collection=teaching-set")
        page.click("#browse")
        expect(page.locator("#collection")).to_have_value("Teaching set")
        page.select_option("#organism", "Mouse")
        expect(page.locator(".specimen")).to_have_count(1)
        expect(page.locator(".specimen")).to_contain_text("Liver")
        page.select_option("#collection", "Human atlas")
        expect(page.locator(".specimen")).to_have_count(0)
        page.click("#reset")
        expect(page.locator(".specimen")).to_have_count(2)
        page.fill("#query", "human kidney")
        expect(page.locator(".specimen")).to_have_count(1)
        page.fill("#query", "")
        page.select_option("#organism", "Mouse")
        page.click("#rows")
        page.click(".specimen")
        page.reload()
        expect(page.locator("#title")).to_have_text("Liver")
        expect(page.locator("#position")).to_have_text("1 / 1")
        page.click("#browse")
        expect(page.locator("#organism")).to_have_value("Mouse")
        expect(page.locator("#rows")).to_have_attribute("aria-pressed", "true")

    def draw_line(self, page):
        page.click("#draw")
        box = page.locator("#ink").bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 60, y + 40, steps=5)
        page.mouse.up()
        expect(page.locator("#undo")).to_be_enabled()

    def test_bad_notes_do_not_block_navigation(self):
        page = self.new_page()
        page.route("**/Kidney.json", lambda route: route.fulfill(json={"pins": [None]}))
        page.goto(server.ORIGIN)
        expect(page.locator("#pdf")).to_be_enabled()
        expect(page.locator("#hint")).to_contain_text("Could not read notes")
        page.click("#next")
        expect(page.locator("#title")).to_have_text("Liver")

    def test_partial_notes_and_pin_tool(self):
        page = self.new_page()
        pin = {"x": 20, "y": 30, "text": "Test pin"}
        page.route("**/Kidney.json", lambda route: route.fulfill(json={"pins": [pin]}))
        page.route(
            "**/Liver.json",
            lambda route: route.fulfill(json={"strokes": [[[1, 2], [3, 4]]]}),
        )
        page.goto(server.ORIGIN)
        expect(page.locator("#list")).to_contain_text("Test pin")
        page.click("#add")
        self.draw_line(page)
        expect(page.locator("#add")).to_have_text("Add pin")
        page.click("#add")
        page.once("dialog", lambda dialog: dialog.accept("New pin"))
        page.locator("#view").click(position={"x": 500, "y": 300}, force=True)
        expect(page.locator("#list")).to_contain_text("New pin")
        remove = page.get_by_role("button", name="Remove pin 1")
        page.once("dialog", lambda dialog: dialog.dismiss())
        remove.click()
        expect(page.locator(".pin")).to_have_count(2)
        page.once("dialog", lambda dialog: dialog.accept())
        remove.click()
        expect(page.locator(".pin")).to_have_text("1")
        expect(page.locator("#list")).to_contain_text("1. New pin")
        expect(page.locator("#list")).not_to_contain_text("Test pin")
        page.click("#next")
        expect(page.locator("#pdf")).to_be_enabled()
        expect(page.locator("#list")).to_be_empty()
        expect(page.locator("#lines > *")).to_have_count(1)

    def test_atlas_credits(self):
        def respond(notes):
            return lambda route: route.fulfill(json=notes)

        mouse = {"name": "Kaufman Atlas", "url": "https://doi.org/10.7488/ds/700"}
        for notes, label in [
            ({"credit": mouse}, "Kaufman Atlas"),
            ({"credit": {**mouse, "url": "javascript:alert(1)"}}, None),
            ({"credit": {"name": "Kaufman Atlas"}}, None),
            ({}, None),
        ]:
            page = self.new_page()
            page.route("**/Kidney.json", respond(notes))
            page.goto(server.ORIGIN)
            expect(page.locator("#pdf")).to_be_enabled()
            expect(page.locator("#license")).to_be_hidden()
            if label:
                expect(page.locator("#source")).to_have_text(label)
                expect(page.locator("#credit")).to_be_visible()
            else:
                expect(page.locator("#credit")).to_be_hidden()

    def test_exports_after_removing_pin(self):
        page = self.new_page()
        pins = [
            {"x": 20, "y": 30, "text": "Deleted pin"},
            {"x": 50, "y": 60, "text": "Kept pin"},
        ]
        source = "https://doi.org/10.7488/ds/700"
        credit = {
            "name": "Kaufman Atlas",
            "url": source,
            "change": "Adapted pins",
            "license": {
                "name": "CC BY 4.0",
                "url": "https://creativecommons.org/licenses/by/4.0/",
            },
        }
        page.route(
            "**/Kidney.json",
            lambda route: route.fulfill(json={"pins": pins, "credit": credit}),
        )
        page.goto(server.ORIGIN)
        expect(page.locator("#source")).to_have_text("Kaufman Atlas")
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Remove pin 1").click()
        page.fill("#comment", "Private comment")
        page.once("dialog", lambda dialog: dialog.accept())
        with page.expect_download() as event:
            page.click("#save")
        data = event.value.path().read_text()
        self.assertEqual(json.loads(data)["pins"], pins[1:])
        self.assertNotIn("Private comment", data)
        expect(page.locator("#licenseLink")).to_have_text("CC BY 4.0")
        self.assertEqual(json.loads(data)["credit"], credit)

        # PDF pages are JPEGs. Observe the text drawn before compression.
        page.evaluate(
            """() => {
                window.drawn = [];
                const proto = CanvasRenderingContext2D.prototype;
                const draw = proto.fillText;
                proto.fillText = function(text, ...args) {
                    window.drawn.push(text);
                    return draw.call(this, text, ...args);
                };
            }"""
        )
        for button in ("#pdf", "#allPdf"):
            if button == "#allPdf":
                page.click("#saveSlide")
            page.evaluate("window.drawn = []")
            page.once("dialog", lambda dialog: dialog.accept())
            with page.expect_download():
                page.click(button)
            text = page.evaluate("window.drawn")
            self.assertIn("1. Kept pin", text)
            self.assertIn(source, text)
            self.assertTrue(
                any(
                    "Kaufman Atlas" in str(line) and "CC BY" in str(line)
                    for line in text
                )
            )
            self.assertIn("Private comment", text)
            self.assertNotIn("1. Deleted pin", text)

    def test_download_names_and_cancel(self):
        page = self.open_viewer()
        downloads = []
        page.on("download", lambda file: downloads.append(file.suggested_filename))
        for button in ("#pdf", "#save"):
            page.once("dialog", lambda dialog: dialog.dismiss())
            page.click(button)
        expect(page.locator("#pdf")).to_be_enabled()
        page.once("dialog", lambda dialog: dialog.accept("  My notes  "))
        with page.expect_download():
            page.click("#save")
        self.assertEqual(downloads, ["My notes.json"])

    def test_unload_warning(self):
        page = self.open_viewer()
        check = "() => !dispatchEvent(new Event('beforeunload', {cancelable: true}))"
        self.assertFalse(page.evaluate(check))
        page.fill("#comment", "Private")
        self.assertTrue(page.evaluate(check))
        page.fill("#comment", "")
        self.assertFalse(page.evaluate(check))
        page.click("#saveSlide")
        self.assertTrue(page.evaluate(check))

    def test_library_drawing_and_pdf(self):
        page = self.open_viewer()
        page.click("#browse")
        page.click("#rows")
        page.fill("#query", "liver")
        expect(page.locator(".specimen")).to_have_count(1)
        page.fill("#query", "")
        page.locator(".specimen").first.click()
        self.draw_line(page)
        page.fill("#comment", "My note")
        page.click("#saveSlide")
        page.click("#next")
        expect(page.locator("#title")).to_have_text("Liver")
        page.click("#saveSlide")
        expect(page.locator("#setCount")).to_have_text("2")
        page.select_option("#savedSlides", "Kidney")
        expect(page.locator("#comment")).to_have_value("My note")
        expect(page.locator("#lines > *")).to_have_count(1)
        for button, count in [("#pdf", 1), ("#allPdf", 2)]:
            page.once("dialog", lambda dialog: dialog.accept("My study.PDF"))
            with page.expect_download(timeout=10000) as event:
                page.click(button)
            self.assertEqual(event.value.suggested_filename, "My study.pdf")
            data = base64.b64encode(event.value.path().read_bytes()).decode()
            pages = page.evaluate(
                "async data => (await PDFLib.PDFDocument.load(data)).getPageCount()",
                data,
            )
            self.assertEqual(pages, count)

    def test_campus_presentation_omits_local_key(self):
        page = self.new_page()
        campus = "https://slides.example.edu"

        def gateway(route):
            if route.request.method == "POST":
                route.fulfill(status=403)
            else:
                url = server.ORIGIN + route.request.url.removeprefix(campus)
                route.fulfill(response=route.fetch(url=url))

        page.route(campus + "/**", gateway)
        page.goto(campus)
        expect(page.locator("#pdf")).to_be_enabled()
        page.once("dialog", lambda dialog: dialog.accept())
        with page.expect_request(campus + "/live/") as request:
            page.click("#present")
        self.assertNotIn("x-presenter", request.value.headers)

    def start_class(self):
        teacher = self.open_viewer()
        teacher.fill("#comment", "Private")
        teacher.once("dialog", lambda dialog: dialog.accept(server.KEY))
        teacher.click("#present")
        expect(teacher.locator("#qr")).to_be_visible()
        code = teacher.inner_text("#joinCode")
        teacher.click("#doneCard")
        student = self.open_viewer("?session=" + code)
        expect(student.locator("body.following")).to_have_count(1)
        expect(student.locator("#comment")).to_have_value("")
        return teacher, student

    def test_stale_notes_on_leave(self):
        teacher, student = self.start_class()
        pending = []
        student.route("**/Liver.json", lambda route: pending.append(route))
        teacher.click("#next")
        expect(student.locator("#title")).to_have_text("Liver")
        student.wait_for_function("() => document.querySelector('#pdf').disabled")
        student.wait_for_function(
            "async () => !!(await import('/state.js')).active.item"
        )
        student.click("#leave")
        expect(student.locator("#title")).to_have_text("Kidney")
        expect(student.locator("#pdf")).to_be_enabled()
        pending[0].fulfill(json={"pins": [{"x": 1, "y": 2, "text": "Stale pin"}]})
        student.evaluate(
            "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
        )
        expect(student.locator("#list")).to_be_empty()
        teacher.click("#present")

    def test_presenter_reload_ends_room(self):
        teacher, student = self.start_class()
        teacher.once("dialog", lambda dialog: dialog.accept())
        teacher.reload()
        expect(student.locator("body.following")).to_have_count(0)
        expect(student.locator("#state")).to_have_text("Session ended")

    def test_stop_during_update(self):
        teacher, student = self.start_class()
        pending = []
        teacher.route("**/live/*", lambda route: pending.append(route), times=1)
        with teacher.expect_request("**/live/*"):
            teacher.click("#plus")
        teacher.click("#present")
        expect(teacher.locator("#state")).to_contain_text("Stopping")
        pending[0].continue_()
        expect(teacher.locator("#state")).to_have_text("Presentation ended")
        expect(student.locator("body.following")).to_have_count(0)

    def test_failed_teacher_slide_restores_student_view(self):
        teacher, student = self.start_class()
        student.route("**/Liver.dzi", lambda route: route.fulfill(status=404), times=1)
        teacher.click("#next")
        expect(student.locator("#state")).to_contain_text("Following paused")
        expect(student.locator("#pdf")).to_be_enabled()
        expect(student.locator("#title")).to_have_text("Kidney")
        student.click("#follow")
        expect(student.locator("#title")).to_have_text("Liver")
        expect(student.locator("#pdf")).to_be_enabled()
        teacher.click("#present")

    def test_independent_presenters(self):
        first, a = self.start_class()
        second, b = self.start_class()
        first.click("#next")
        expect(a.locator("#title")).to_have_text("Liver")
        expect(b.locator("#title")).to_have_text("Kidney")
        a.fill("#comment", "Student note")
        expect(first.locator("#comment")).to_have_value("")
        a.click("#saveSlide")
        expect(a.locator("#setCount")).to_have_text("1")
        expect(first.locator("#savedSlides option[value=Liver]")).to_have_count(0)
        expect(a.locator("#savedSlides option[value=Liver]")).to_have_count(1)
        first.click("#previous")
        second.click("#next")
        expect(a.locator("#title")).to_have_text("Kidney")
        expect(b.locator("#title")).to_have_text("Liver")
        expect(a.locator("#comment")).to_have_value("")
        first.click("#next")
        expect(a.locator("#comment")).to_have_value("Student note")
        expect(b.locator("#comment")).to_have_value("")
        expect(first.locator("#comment")).to_have_value("")
        for teacher, student in [(first, a), (second, b)]:
            teacher.click("#present")
            expect(student.locator("body.following")).to_have_count(0)
            expect(teacher.locator("#comment")).to_have_value("Private")

    def test_direct_session_join_skips_first_slide(self):
        teacher = self.open_viewer("?slide=Liver")
        teacher.once("dialog", lambda dialog: dialog.accept(server.KEY))
        teacher.click("#present")
        code = teacher.inner_text("#joinCode")
        teacher.click("#doneCard")
        requests = []
        student = self.new_page()
        student.on("request", lambda req: requests.append(req.url))
        link = "?session=" + code
        student.goto(server.ORIGIN + "/" + link + "&slide=Kidney#query=no-such-tissue")
        expect(student.locator("body.following")).to_have_count(1)
        expect(student.locator("#title")).to_have_text("Liver")
        expect(student.locator("#pdf")).to_be_enabled()
        self.assertFalse(any("/slides/Kidney" in url for url in requests))
        student.click("#leave")
        expect(student.locator("#title")).to_have_text("Kidney")
        expect(student.locator("#pdf")).to_be_enabled()
        expect(student.locator("#position")).to_have_text("1 / 2")
        student.reload()
        expect(student.locator("#pdf")).to_be_enabled()
        teacher.click("#present")
        expect(teacher.locator("#state")).to_have_text("Presentation ended")

        expired = self.open_viewer(link + "#query=no-such-tissue")
        expect(expired.locator("#title")).to_have_text("Kidney")
        expect(expired.locator("#state")).to_have_text("Session not found or ended")

    def test_invalid_join_keeps_matching_filters(self):
        student = self.open_viewer("?session=bad#query=liver")
        expect(student.locator("#state")).to_have_text("Enter an eight-character code")
        expect(student.locator("#title")).to_have_text("Liver")
        expect(student.locator("#position")).to_have_text("1 / 1")


if __name__ == "__main__":
    unittest.main()
