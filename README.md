<h1 align="center">
  <img src="docs/tessera.png" width="72" align="middle" alt="A smiling pink cell dissolving into mosaic tiles">
  Tessera
</h1>

<p align="center">
  <strong>Virtual microscopy for teaching and learning.</strong><br>
  <a href="#quick-start">Quick start</a> ·
  <a href="#using-tessera">Guide</a> ·
  <a href="#building-your-library">Library</a> ·
  <a href="#hosting-at-a-university">Hosting</a>
</p>

<p align="center">
  <img src="docs/tessera-demo.gif" width="924" alt="A teacher finds a kidney slide, zooms to a pin, circles a glomerulus, exports a PDF and shares a live annotation with a student."><br>
  <sub>Slide images from the <a href="https://www.proteinatlas.org/learn/dictionary/normal/kidney">Human Protein Atlas</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>). Annotations added for this demo. <a href="tools/atlas/sample.csv">Slide sources</a> · <a href="tools/atlas/README.md#credits-and-reuse">Credits</a></sub>
</p>

- **Browse** a slide library by organ, stain, organism or collection.
- **Annotate** slides with pins and drawings.
- **Save** fields of interest and download them as a PDF with your own comments.
- **Teach live**: students follow your view by scanning a QR code.
- **Stay simple**: no accounts, database, cloud service or build step. Everything runs from one small Python server.

## Quick start

Install [Pixi](https://pixi.sh/), open a terminal in this folder and run

```sh
pixi run start
```

Then open [Tessera](http://127.0.0.1:8770/). Stop the server with Ctrl+C.

By default the first run downloads the locked environment and creates a synthetic sample slide if the library is empty. Later runs reuse both. To use an [external library](#external-library), set `TESSERA_LIBRARY` before starting. The lockfile covers Apple Silicon and Linux x86-64.

For 11 real tissue examples in the default library, run `pixi run atlas` once and refresh the page. See [Sample slides](#sample-slides) for the separate 1,000-slide build or [Add a collection](#add-a-collection) for your own material.

To use another port, run `TESSERA_PORT=8771 pixi run start` and open [port 8771](http://127.0.0.1:8771/). Any free port from 1024 to 65535 works, and local join links and QR codes follow it.

## Using Tessera

### Browse

Select **Browse slides** or press **⌘ K** / **Ctrl K**.

- **Search:** words match the slide ID, title, organism, organ, stain, category and collections.
- **Filter and view:** combine filters, and switch between Grid and List.
- **Step through:** **Previous** and **Next** in the header move through the current selection.
- **Cancel or reset:** Escape closes the library without changing anything. **Clear all** removes every filter.

Tessera opens the first matching slide unless the link names one. If a link points to a slide or collection that no longer exists, pick another from the library. If a slide fails to open, use **Browse slides** to retry.

**Collection links for Moodle**: choose a collection, then **Copy collection link**. For example, [Human Protein Atlas](http://127.0.0.1:8770/?collection=human-protein-atlas) opens just that collection. Links filter the library but don't restrict access.

### Annotate

- **Draw:** choose **Draw** and drag. **Erase** removes a stroke and **Undo** steps back. Select **Pan** to move around again.
- **Add a pin:** choose **Add pin**, click the slide and type a note. Selecting a note in the list zooms to it.
- **Remove a pin:** choose **×** beside its note. The remaining pins are renumbered.
- **Export notes:** downloads the slide's pins and drawings as JSON, including hidden ones but not your private comments. To publish the notes for everyone, see [Add a collection](#add-a-collection).

When you present, Tessera sends your view, visible pins and finished drawings to the server for followers. Your private comments stay in your browser tab. Editing a slide never changes the original files on the server.

### Save slides and download PDFs

- **Save slide** adds the current view to **Session slides**. The numbered menu and its arrows revisit saved slides in the order you saved them. Slides you edit are saved automatically when you move on.
- **Download PDF** → **Current slide** exports the view on screen. **Saved set** exports one page per saved slide.
- **Clear set** empties the list and keeps the current view open.

PDFs include the visible drawings, the pins in the frame with their notes, the source credit and your **Private comments**. Long notes make the page taller. When downloading, accept the suggested filename or type your own. Cancel skips the download.

Wait for the field to sharpen before saving. Your browser builds the PDF locally and never uploads it.

> **Your work lives in this tab.** Reloading or closing it discards saved slides, edits and comments. Tessera asks the browser to warn you first, but some browsers skip the warning, so download what you need.

### Teach a live session

1. **Start:** open a slide and choose **Present**. On a local install, enter the presenter key printed in the terminal, or the one set through `PRESENTER_KEY`, and keep it private. On campus, the university gateway checks your SSO permissions. You never need to enter a presenter key.
2. **Share:** project the QR card, or share the link (**Copy join link**) or the eight-character code. **Show QR** reopens the card. The code only lets students follow, never present.
3. **Teach:** move between slides with the library or the arrows. Students see your slide, view, visible pins and finished strokes. **Save slide** builds a teaching set, which is separate from any set you had before presenting.
4. **Finish:** download any teaching PDFs you need, then choose **Stop presenting**. This ends your class only, clears the teaching set and restores your earlier view.

Closing or reloading the presenter tab also ends the class. If the browser crashes or the connection drops, the class ends by itself after the idle timeout.

Several teachers can present at once, even on the same slide. Restarting the server ends all classes. Links made on `127.0.0.1` only work on that computer, so use the university address to teach across devices.

### Follow as a student

A join link opens directly on the teacher's slide. If you already have a slide open, choose **Join session** and type the code to keep your place.

When you leave a class you joined by link, or if the link has expired, Tessera opens the slide specified in the link or the first matching slide. If the filters match nothing, Tessera clears them and opens the first slide in the library.

- **Save slide** keeps a private copy of the teacher's view, together with your own comments.
- **Explore independently** returns you to your own slides, where you can annotate saved views. **Resume following** catches up with the teacher.
- **Leave session** disconnects. Your saved set stays in the tab after the class ends.

## Building your library

### External library

A library is a folder holding a `slides/` directory and an optional `library.csv`. By default, the Tessera checkout itself is the library. To use another folder, such as one on a mounted filesystem, set `TESSERA_LIBRARY` to its absolute path.

```text
/data/histology/
├── library.csv              optional catalogue
└── slides/                  required directory
    ├── case01.dzi
    ├── case01_files/
    └── case01.json          optional notes
```

```sh
TESSERA_LIBRARY=/data/histology pixi run start
```

Tessera reads only this library and skips demo generation, even when the directory is empty. A missing `slides/` directory or a symlink in its path stops startup. Use a physical path without `..` components. Unset the variable to use the checkout again. The viewer assets and `config.toml` always come from the checkout.

Multiple instances can read the same library. Give each a read-only mount and a different port on the same host. For example, run this in another terminal while the first instance runs on port 8770.

```sh
TESSERA_LIBRARY=/data/histology TESSERA_PORT=8771 pixi run start
```

Each instance has its own live sessions. Keep the presenter and followers on the same instance. All readers see the same published collection. Use one administrator to publish changes.

### Add a collection

A collection is a name in a CSV column. All slides share one directory, and the same slide can belong to several collections without duplicating any tiles.

```text
Tessera/
├── library.csv                   optional catalogue for the entire library
└── slides/
    ├── case01.dzi                required Deep Zoom descriptor
    ├── case01_files/             required matching tile pyramid
    │   ├── 0/0_0.jpg
    │   ├── 1/0_0.jpg
    │   └── …                     all levels through full resolution
    └── case01.json               optional pins and drawings
```

Run all commands below from the Tessera checkout so Pixi can find the project. For an [external library](#external-library), edit its `library.csv` in step 3 and set `library` to its absolute path in step 4.

**1. Prepare the slide.** Choose a unique ID of 1–100 ASCII letters, digits, underscores or hyphens. Case matters. Keep originals outside the checkout. Tessera reads Deep Zoom pyramids with JPEG or PNG tiles. Use `.jpg` for library thumbnails, which come from level 7. A single TIFF, SVS, NDPI or JPEG file must first be converted.

If you already have a compatible DZI, keep its descriptor and matching `_files` directory together. Otherwise, check that the installed libvips/OpenSlide build reads your file and convert in a private staging directory. Use an unused ID for every new slide.

```sh
mkdir -p ../prepared
pixi run vipsheader "/path/to/sample.svs"
pixi run vips dzsave "/path/to/sample.svs" ../prepared/case01 --tile-size 256 --overlap 0 --suffix ".jpg[Q=88]" --strip
```

Inspect the output for identifying pixels, labels and metadata. Stripping metadata cannot remove text printed in the image. Keep the staging area and originals outside the served tree.

**2. Add teaching notes if needed.** Use **Export notes** in Tessera or create `case01.json` with integer pixel coordinates measured from the top left of the full DZI image. The example uses one pin and one drawing stroke.

```json
{
  "pins": [{"x": 400, "y": 260, "text": "Compare the adjacent fields"}],
  "strokes": [[[310, 240], [340, 220], [370, 240]]]
}
```

Use a JSON object. Both `pins` and `strokes` are optional. To show a source in the header and PDFs, add a `credit` field to the same object. Supply a name and HTTPS link. Include `change` and `license` only when applicable. Tessera assumes no default licence.

```json
{
  "credit": {
    "name": "Example teaching collection",
    "url": "https://example.org/slides/42",
    "change": "Reduced resolution",
    "license": {"name": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/"}
  }
}
```

Personal comments are excluded from this file. Anyone with library access can retrieve the notes, including hidden pins.

**3. Add a catalogue row.** Edit `library.csv` in the library folder. For a first library, create it with the header below. Append one row per slide ID. To add an existing slide to another collection, update that row.

```csv
id,title,organism,organ,stain,category,collections
case01,Renal cortex,Human,Kidney,H&E,Normal,Renal histology|First-year teaching
case02,"Kidney, transverse",Mouse,Kidney,PAS,Normal,Renal histology
```

**4. Publish and verify.** With an unused ID, copy the tiles and optional notes first, then the descriptor. Publishing a descriptor makes the slide discoverable even if its catalogue row is missing. Avoid symlinks. When replacing existing material, schedule maintenance and back up the library first.

```sh
library=.  # For external storage, use library=/data/histology
mkdir -p "$library/slides" &&
  cp -R ../prepared/case01_files "$library/slides/" &&
  { test ! -f ../prepared/case01.json || cp ../prepared/case01.json "$library/slides/"; } &&
  cp ../prepared/case01.dzi "$library/slides/"
```

Refresh the viewer, open [case01](http://127.0.0.1:8770/?slide=case01), zoom in, check pins and filter by **Renal histology**. Use **Copy collection link** to share it in Moodle. No server restart or index rebuild is needed. In the checkout, Git ignores both `library.csv` and `slides/`. Back them up together.

### The catalogue

The catalogue is optional. Without `library.csv`, Tessera uses slide IDs as titles, including `demo` for the synthetic slide. Save comma-separated UTF-8 with the exact header above. Quote values containing commas and double any embedded quotation marks. If decoding or CSV parsing fails, the server logs a warning and lists slide IDs until the file is fixed. If a temporary read error prevents access to the CSV, the viewer still lists slide IDs. Refresh the viewer to retry without editing the CSV or restarting Tessera.

| Column | Meaning |
| --- | --- |
| id | Exact slide filename without `.dzi`, including case |
| title | Student-facing title or a neutral case number |
| organism | Optional, such as `Human` or `Mouse` |
| organ, stain, category | Optional, searchable fields |
| collections | Optional sets separated by `\|`, such as `Human Protein Atlas\|First-year teaching` |

Tessera keeps one copy of the public catalogue in server memory. It checks the slide directory and CSV for changes on each catalogue request and refreshes automatically. On network storage, allow for filesystem metadata delays. The server still checks the descriptor and file path on each slide request.

Only slides in the selected slide directory appear. Slides missing from the catalogue use their ID as the title. Everyone who can open Tessera can see every field and slide ID, so use neutral names for assessments. Give collections names that stay distinct once lowercased with hyphens, because that is how collection links match them.

### Sample slides

Use one command to choose a dataset. The existing viewer and all custom libraries work without downloading either one.

| Command | Result | Destination |
| --- | --- | --- |
| `pixi run atlas` | 10 Human Protein Atlas survey slides and a higher-resolution kidney | The checkout's `slides/` |
| `pixi run atlas full --plan` | Show the selection counts without fetching data | Terminal only |
| `pixi run atlas full` | 50 full-resolution human sections, 650 human IHC images and 300 mouse sections | Separate `../atlas-full/` directory |

The demo and sample preparation commands always target the checkout, even when `TESSERA_LIBRARY` is set. The sample skips existing descriptors and creates `library.csv` from [sample.csv](tools/atlas/sample.csv) if absent. Existing catalogues stay unchanged. Keep full builds outside the checkout so generated slides and working files stay out of Git. To skip the synthetic demo on a fresh install, run `pixi run atlas` before the first `pixi run start`. Otherwise remove only `demo.dzi`, `demo.json` and the `demo_files/` directory from `slides/` once the samples are in. `pixi run demo` regenerates the demo and resets its notes.

**The full build is large.** Start with `pixi run atlas full --per-collection 1` for a three-slide trial. Check the [atlas guide](tools/atlas/README.md) for storage, resuming, publishing and source credits. All downloaded slides work offline.

## Configuration

Edit `config.toml`, then restart Tessera and reload open tabs. Restarting ends live classes and reloading clears unsaved work, so download PDFs first. Keep passwords and sign-in settings out of this file.

Every setting is a whole number of at least 1 unless noted. Browsers receive only the `[viewer]` section.

| Setting | Default | Effect |
| --- | ---: | --- |
| `[server]` · `max_sessions` | 32 | Teachers presenting at the same time. It does not cap student numbers. |
| `[server]` · `session_seconds` | 180 | Idle seconds before a class without presenter updates expires. It must be longer than `pollMs + heartbeatMs`, with room for several heartbeats. |
| `[server]` · `max_view_bytes` | 2,000,000 | Largest view a presenter can share. |
| `[server]` · `concurrency_limit` | 256 | Uvicorn returns HTTP 503 when open connections or active tasks reach this limit. Minimum 2. |
| `[server]` · `tile_cache_seconds` | 0 | Zero turns browser caching off. A positive value lets browsers privately cache slide images for that many seconds (see [Hosting](#hosting-at-a-university)). |
| `[viewer]` · `pollMs` | 1000 | Milliseconds between student updates. Longer means fewer requests but slower following. |
| `[viewer]` · `heartbeatMs` | 5000 | Milliseconds between presenter updates when the view doesn't change. |
| `[viewer]` · `snapshotMiB` | 64 | Per-tab memory budget for saved-slide images. The oldest images are dropped first and rebuilt from the server when exported. |
| `[viewer]` · `snapshotPixels` | 2048 | Longest side of a saved-slide image, in pixels. |
| `[viewer]` · `pageSize` | 24 | Library results per page. |
| `[viewer]` · `imageLoaderLimit` | 4 | Concurrent downloads per image loader. Lower values soften request bursts but may slow zooming. |

The viewer and PDF renderer allow one retry after a one-second delay if a tile fails to load. Test simultaneous zooms and slide changes on representative images before tuning the limits. Check for HTTP 503 responses even if the viewer looks ready. If Uvicorn logs `Exceeded concurrency limit`, check server resources before raising the limit.

## Hosting at a university

Tessera has no user accounts, sign-in pages, uploads or database. Everyone admitted can read the whole published collection, including notes files, so use a separate installation if courses need different access. Moodle links work directly, while embedding Tessera in another site's frame is blocked.

1. **Prepare slides offline** with an administrator account and publish them as in [Add a collection](#add-a-collection), copying each `.dzi` last. Keep originals elsewhere, and remove the synthetic sample before publishing.
2. **Install and run** the production environment, setting the real public address and supplying `TESSERA_GATEWAY_SECRET` through the service environment before startup:

   ```sh
   pixi install --locked -e production
   TESSERA_ORIGIN=https://tessera.example.edu pixi run -e production serve
   ```

   - **Secret:** use at least 32 characters. Generate a random secret with `openssl rand -base64 32`. Store it only in the service environment and the gateway configuration, never in `config.toml` or Git. Tessera refuses to start on campus without it.
   - **External library:** set `TESSERA_LIBRARY` in the service environment to use [shared storage](#external-library). Keep the library outside the web root.
   - **Permissions:** give the service account read-only access to the project and slides, and use a read-only mount for slides if you can. Keep Pixi's cache separate.
   - **Address:** Tessera listens only on 127.0.0.1, port 8770 by default. If you set `TESSERA_PORT`, point the gateway at it.
   - **Environment:** this one leaves out the slide preparation and test tools. An already provisioned environment can run `python -B server.py` directly.
3. **Put the entire site behind campus HTTPS and sign-in** on a dedicated host.
   - Forward every route to Tessera, and preserve the public `Host` and `Origin` headers.
   - Redirect HTTP to HTTPS and send `Strict-Transport-Security` over HTTPS.
   - Block direct access to the backend, and keep its loopback interface away from untrusted local processes.
   - Don't serve the `public` or `slides` folders separately, so Tessera's path checks always apply.
   - Make sure the sign-in redirect keeps the `?session=` part of join links.
4. **Let the gateway decide who presents.**
   - Map an SSO group or policy to presenter access at the gateway. IT can change who presents without changing Tessera. Tessera does not read SSO claims itself.
   - Strip any incoming `X-Tessera-Presenter` header.
   - For authorized presenters only, allow POST to `/live/` and `/live/{code}` and set `X-Tessera-Presenter` to the gateway secret. Everyone else needs only GET and HEAD.
   - Only the gateway and Tessera share this secret. Keep it out of browsers. It authorizes presentation requests only. The gateway must enforce sign-in for every route.
   - Pass `X-Session-Token` through unchanged. Never log it or the secret.
   - Setting an external HTTPS `TESSERA_ORIGIN` disables the local `PRESENTER_KEY`. It cannot override campus policy.
5. **Apply timeouts, rate limits and a 2,000,000-byte request limit** at the gateway. Don't log request bodies, presenter secrets or sensitive slide names. Tessera itself keeps no access log.

**Caching:** keep `tile_cache_seconds = 0` on shared computers. With a positive value, only slide descriptors and image tiles get `Cache-Control: private, max-age=N`, so a browser may reuse them after logout, or after a slide has been replaced, until they expire. Everything else stays `private, no-store`. Make sure the gateway preserves these headers.

Each Tessera instance runs one worker, even if `WEB_CONCURRENCY` is set. Live classes are held in memory. All live requests must reach the same instance. Each shared view is limited to 500 pins of up to 2,000 characters, 1,000 strokes and 50,000 points in total. These limits are safeguards, not a measured classroom capacity.

### Campus acceptance checklist

Test through the university gateway before opening a class.

- [ ] Verify signed-out visitors cannot read the library, tiles, notes or live sessions. Repeat after signing out.
- [ ] Confirm a presenter can start a class and a student can follow but cannot present. Verify the gateway strips client-supplied `X-Tessera-Presenter` and injects its own value only for authorized presenter requests.
- [ ] Scan a session QR code while signed out. Verify sign-in preserves `?session=` and returns the student to the right class.
- [ ] Switch slides and share annotations. Confirm private comments stay private and two presenters can teach independently.
- [ ] Stop one class and verify its followers disconnect. In another class, disconnect the presenter without stopping and check expiry after `session_seconds` from the last update.
- [ ] Try real scanner slides at the expected class size. Check loading, zoom, synchronized slide changes and PDF downloads.

### If one process is not enough

Start with one instance behind campus SSO. Change one thing at a time and
repeat the same test. Stop when the class can open, zoom and follow reliably.

1. **Measure on campus.** Complete the [acceptance checklist](#campus-acceptance-checklist).
   Test both shared and different slides, then a live class. Compare first and
   repeat catalogue requests, zoom, slide changes and time to see a teacher's
   update. Count HTTP 503s, retries and missing tiles alongside gateway and
   server CPU, memory, network and storage latency.
2. **If network storage is slow, try a local SSD.** Keep the central library
   for administration. Between classes, stage and verify a complete copy of
   `slides/` and `library.csv` on the app host. The [measured atlas](tools/atlas/README.md#measured-full-build)
   used about 40 GiB for serving. Allow room for staging and rollback.
   Set `TESSERA_LIBRARY` to the absolute, symlink-free directory containing
   `slides/` and `library.csv`. Give Tessera read-only access and restart
   between classes.
3. **If many viewers request the same tiles, evaluate gateway caching.**
   This requires a separate cache policy and security review. Tessera's
   [current headers prohibit shared caching](https://www.rfc-editor.org/rfc/rfc9111.html#section-3).
   Keep it off unless the gateway can authorize every request, including hits,
   and preserve `private, no-store` for browsers. See the safeguards below.
4. **If tile bursts delay live updates, isolate live traffic.** Run two
   instances with different `TESSERA_PORT` values. At the gateway, send
   `/live/` and every `/live/{code}` request to one instance (e.g. port
   8770). Send all other paths to the other instance (e.g. 8771). Both
   instances still expose all routes, so enforce this split at the gateway.
5. **If the static side saturates, add instances.** Distribute only non-live
   traffic across two to four loopback ports (e.g. 8771–8774). Keep the same
   release, public origin, gateway secret, settings and read-only library
   across instances. Keep direct access blocked. Each process has its own
   catalogue cache and concurrency limit.

Before using split routing in class, check that restarting a static instance
leaves active classes running, that two teachers remain isolated and that
both route groups require sign-in. To roll back, route everything to the
live instance between classes.

#### Gateway cache safeguards

Changing `tile_cache_seconds` controls **private browser caching**. Shared
gateway storage would need explicit permission for eligible responses.
Do not globally ignore cache headers. Before enabling a cache, verify the following.

- Authenticate and authorize before every lookup. Separate caches by site,
  library and access policy. Test signed-out and unauthorized requests against
  a warm cache.
- Admit only successful, complete GET responses for published `.dzi`
  descriptors and JPEG or PNG tiles. Exclude notes, the catalogue, configuration,
  live traffic, redirects, errors and responses that set cookies.
- Start with a short lifetime (e.g. five minutes). Combine simultaneous misses
  for the same tile into one upstream request where supported
  ([NGINX example](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_cache_lock)).
  Purge affected entries when replacing or withdrawing slides or changing access.

## Development

- **Server:** `server.py` serves the viewer and slides, reads the catalogue and relays live classes in memory.
- **Frontend:** `public/` holds plain HTML, CSS and native JavaScript modules, with no bundler.
  - `app.js` starts the viewer, and `state.js` holds shared state.
  - `library.js` handles browsing, `viewer.js` and `drawing.js` handle the slide and its annotations, and `deck.js` handles saved slides.
  - `session.js` handles live teaching and `export.js` handles downloads.
- **Vendored libraries:** OpenSeadragon 6.1.1 and pdf-lib 1.17.1 are in `public/vendor/`, with their licences.
- **Tools:** `tools/` holds the synthetic sample generator and the [atlas tools](tools/atlas/README.md).

### Tests

```sh
pixi run test
pixi run -e browser browser-test
```

Run `pixi run fmt` before committing to format the Python code and sort its imports.

- **`pixi run test`** covers server startup and limits, Host checks, served paths and cache headers, catalogue refresh, temporary read errors and malformed CSVs, library discovery, presentation permissions, isolation and expiry, and the offline atlas tools.
- **`browser-test`** drives a real browser over temporary slides. It covers:
  - loading and recovery, including tile retries and malformed notes;
  - search and filters;
  - drawing, pins and source credits;
  - saved views, snapshot eviction and PDF exports;
  - private comments and the unsaved-work warning;
  - live classes, including direct joins, expired links, stale filters and presenters stopping or reloading.

  It needs Playwright Chromium or Google Chrome. Run `pixi run -e browser playwright install chromium` once if neither is installed.

### Release checklist

- **Check the version.** Match the `pixi.toml` workspace version to the Git tag, prefixed with `v`. The server prints it at startup.
- **Run both test suites.** Preview dependency updates with `pixi run check-updates`, and check upstream advisories for the vendored OpenSeadragon and pdf-lib. Repeat after dependency changes and before each term.
- **Before rollout**, complete the [campus acceptance checklist](#campus-acceptance-checklist).
