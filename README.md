# Tessera
Virtual microscopy for teaching and learning.

## Run locally

Install [Pixi](https://pixi.sh/), open a terminal in the repository and run

```sh
pixi run start
```

Open [Tessera](http://127.0.0.1:8770/). The first run downloads the locked environment and generates a synthetic sample if the local library is empty. Later runs reuse both. Stop with Ctrl+C. The lockfile covers Apple Silicon and Linux x86-64. No Node installation, CDN, database or external image service is needed.

To use a different local port, run `TESSERA_PORT=8771 pixi run start` and open [the alternate preview](http://127.0.0.1:8771/). Choose a free port from 1024 to 65535. Local join links and QR codes use that port. Behind the university gateway, `TESSERA_ORIGIN` remains the public HTTPS address.

## Browse and curate slides

Tessera opens the first matching slide in slide ID order unless a link specifies a slide. If a link points to a missing slide or collection, choose a slide from the library. If a slide fails to open, use **Browse slides** to retry it or select another slide.

Select **Browse slides** or press **⌘ K** / **Ctrl K**. Search words match across the slide ID, title, organism, organ, stain, category and collections. Combine filters, switch between Grid and List, then select a result. Previous and Next step through that selection. Press Escape to cancel. To restore all slides, choose **Clear all** and select a slide. Up to 24 results appear per page. The viewer loads small level-7 JPEG tiles as previews only when browsing.

Tessera uses [library.example.csv](library.example.csv) until you create a local `library.csv` in the project root. Copy the example, replace its rows with your own, and save as comma-separated UTF-8. Git ignores the local file. Back it up separately. Refresh Tessera after saving. Use one row per slide and keep the header unchanged.

| Column | Meaning |
| --- | --- |
| id | Exact DZI filename without the extension, including case |
| title | Student-facing title or neutral case number |
| organism | Optional species label, such as `Human` or `Mouse`. Older catalogues without this column still work. |
| organ, stain, category | Optional searchable fields |
| collections | Slide sets or sources separated by a vertical bar, such as `Human Protein Atlas\|First-year teaching` |

Only files actually present in the slide folder appear. Files missing from the CSV use their ID as the title. All listed fields and slide IDs are visible to admitted users. Use neutral file names and metadata for assessments.

The synthetic sample has its own example row. The 11 tissue examples belong to **Human Protein Atlas** and have **Human** as their organism.

Choose a collection and use **Copy collection link** for Moodle. For example, [Human Protein Atlas](http://127.0.0.1:8770/?collection=human-protein-atlas) opens that collection on the local server. The link includes the collection only. Use distinct collection names after converting spaces to hyphens and lowercasing. These filters do not restrict access.

## Optional real tissue samples

Run `pixi run atlas` once from a machine with internet access, then `pixi run start` or refresh an already open viewer. This imports ten normal tissue images from the [Human Protein Atlas histology dictionary](https://www.proteinatlas.org/learn/dictionary/normal) under [CC BY 4.0](https://www.proteinatlas.org/about/licence). See also [Uhlén et al., Science (2015)](https://doi.org/10.1126/science.1260419). Each slide links to its dictionary entry. The original source identifiers are in `tools/download_examples.py`.

The ten survey images contain Deep Zoom levels 0–12 of each image, retaining the original JPEG tiles at those levels. These are survey views for testing, with limited cellular detail. After import the viewer works offline. The files take about 19 MB and are excluded from Git. Existing slide names are skipped. After import, Tessera moves the complete synthetic sample to `.pixi/atlas/synthetic/` only if its notes match the original and the backup folder does not already exist. Edited or unreadable notes leave the sample in place. Only run this task during library preparation.

For a closer look, run `pixi run atlas-hd` to install [Normal kidney (HD)](http://127.0.0.1:8770/?slide=Normal-kidney-HD) as a separate sample. This uses the [same kidney section](https://www.proteinatlas.org/learn/dictionary/normal/kidney) through level 14, giving 10,956 × 10,732 pixels. The survey copy is 2,739 × 2,683 pixels. Both use a subset of the source pyramid. Neither replaces a full-resolution scanner file.

Both downloads are optional and run independently of the server. No source images or generated tiles are included in Git. For your own collection, use the slide preparation instructions below and edit `library.csv` only.

The [standalone atlas tools](tools/atlas/README.md) can also survey public metadata or build a separate 30-slide human and mouse pilot. Neither task changes the active library.

## Save and export a slide set

Everyone can use **Session slides**. Choose **Save slide** for each field of interest. Use the numbered menu or its arrows to revisit slides in save order. The arrows in the header navigate the library instead. The set keeps one entry per slide in first-saved order. During independent exploration and presenting, navigating away also keeps edited slides. The active saved slide uses its latest edits when exported.

While following, **Save slide** freezes the visible teacher view with your own private comments. Saving the same specimen again asks before replacing the snapshot. Choose **Explore independently** to open saved slides and annotate them yourself. The student set stays in that tab after the presentation ends. **Clear set** removes the saved entries and keeps the current view open. Reloading or closing the tab discards temporary work. Tessera requests a browser warning when you have work in progress or are presenting. Some browsers may skip it, so export before leaving.

Under **Teaching notes**, choose **×** beside a note and confirm to remove both the pin and its text. Remaining pins are renumbered. This leaves the original slide files unchanged.

When downloading a PDF or exporting notes, accept the suggested filename or enter your own. Tessera adds the file extension automatically. Cancel skips the download.

**Export notes** downloads the slide’s pins and drawings as JSON, including hidden annotations. Your personal comments stay out of this file.

Under **Download PDF**, choose **Current slide** for the active view without saving it first, or **Saved set** for one page per saved slide. Both PDFs include visible drawings, in-frame pin descriptions, source credit and your latest comments. Long notes extend the page vertically. Both exports run locally. Wait for the field to sharpen before saving. Tessera keeps a JPEG of the visible field and overlays in the tab, up to 2,048 pixels on the long side at the available display resolution. The 64 MiB budget applies to compressed images across sets in that tab. Decoded images, annotations, undo history, viewer tiles and PDF generation use additional memory.

Set export uses cached fields and the current canvas for the active editable slide. Missing, evicted or incompletely loaded views may need a connection to reconstruct the field. Eviction removes the oldest snapshots first and keeps the slide records. Clear set releases that set’s snapshots. No snapshots are uploaded or written to browser storage. Normal navigation and following a presentation still require the server.

## Teach a session

1. Open a slide and choose **Present**. Locally, enter the key printed in the interactive terminal or supplied through `PRESENTER_KEY`. On campus the gateway authorizes presenters.
2. Project the QR card that opens automatically. Choose **Show QR** to reopen it, **Copy join link** to share a URL, or share the eight-character code. Segno generates the QR locally from the configured public origin and the student code. The presenter token stays out of the link. Students open the link or choose **Join session** in the same viewer and type the code. Codes are for following only. Keep the local presenter key private.
3. Switch slides with the library or arrows. Students follow the active slide, viewport, visible pins and completed strokes. A second teacher can present the same slide using a separate session. Use **Save slide** to add an entry under **Session slides**. Slides with drawings, pins or comments are added automatically when you navigate away. Select an entry to return to its saved viewport, visible layers, annotations, undo history and private comments. This teaching set lives only in the presenter tab, separate from any personal set you had before presenting.
4. **Explore independently** restores a student's previous slide and annotations. **Resume following** returns to the current teaching view. **Leave session** disconnects. Comments stay in each browser. Download the PDF for the currently visible view before leaving.
5. Export any teacher drafts you need before **Stop presenting**. This clears the temporary set, restores the view from before presenting and ends just that class. On reload or close, the teacher tab also tries to end the room. If the browser exits abruptly or the connection fails, the room expires after the idle timeout. Start a new session to present again.

One server process serves all classes. Each session holds one validated view in memory. Followers poll every second. Idle sessions expire after 180 seconds without presenter updates. Restarting Tessera ends all sessions. Links generated on localhost work on the same machine only. Use the university hostname for teaching across devices. The SSO gateway must preserve the session query parameter when redirecting back after login.

## Add a slide

Keep original files outside the repository. Use a de-identified sample supported by the installed libvips/OpenSlide build. Create `public/slides/` first if needed. In a separate terminal, choose a new short name using letters, digits, underscores or hyphens.

```sh
pixi run vips dzsave "/path/to/sample.svs" public/slides/case01 --tile-size 256 --overlap 0 --suffix ".jpg[Q=88]" --strip
```

Refresh the library or open [case01](http://127.0.0.1:8770/?slide=case01). To publish annotations, rename the exported JSON to match the slide if needed and place `case01.json` beside `case01.dzi`. The JSON can contain `pins`, `strokes` or both. A plain array of pins also works. The tiles, DZI and annotations under `public/slides/` are ignored by Git. Only the listed application assets and matched DZI, JSON and tile paths are served. Avoid symlinks. Inspect the converted pixels and files before sharing. Hidden annotations are not an access control mechanism.

## Configuration

Edit `config.toml`, restart Tessera and reload open tabs. Restarting ends live sessions and reloading clears private work. Export any PDFs first. Keep credentials and SSO configuration outside this file.

Every setting is a whole number of at least 1 unless noted. The browser receives only the `[viewer]` section, through `/config.json`.

| Setting | Default | Effect |
| --- | ---: | --- |
| `[server]` · `max_sessions` | 32 | Teachers presenting at the same time. It does not cap student numbers. |
| `[server]` · `session_seconds` | 180 | Idle seconds before a presentation expires without presenter updates. The timeout in milliseconds must exceed `pollMs + heartbeatMs`. Allow room for several heartbeats. |
| `[server]` · `max_view_bytes` | 2,000,000 | Largest shared view a presenter can send. |
| `[server]` · `concurrency_limit` | 256 | Uvicorn limits concurrent connections or tasks. At the limit, requests can receive HTTP 503. Minimum 2. This does not measure student capacity. |
| `[server]` · `tile_cache_seconds` | 0 | Zero disables HTTP storage. A positive value allows a private browser cache for slide descriptors and image tiles for that many seconds. |
| `[viewer]` · `pollMs` | 1000 | Milliseconds between follower updates. A longer interval reduces requests and slows following. |
| `[viewer]` · `heartbeatMs` | 5000 | Milliseconds between presenter updates when the view is unchanged. |
| `[viewer]` · `snapshotMiB` | 64 | Per-tab budget for compressed saved-slide images. |
| `[viewer]` · `snapshotPixels` | 2048 | Maximum length of the longer side of saved snapshots, in pixels. |
| `[viewer]` · `pageSize` | 24 | Library results per page. |
| `[viewer]` · `imageLoaderLimit` | 6 | Maximum concurrent image loads per OpenSeadragon viewer, including the separate viewer used to rebuild uncached PDF pages. |

Keep the defaults until you test simultaneous slide changes with representative images. Lowering the image loader limit can reduce request bursts but may slow down zooming. See the [development note](_development.md) for a possible future routing change.

## Layout and checks

- `server.py` serves the viewer, discovers DZI files and relays temporary presentations in memory. `/library.json` returns one object per slide with its ID and available teaching fields.
- `public/` contains plain HTML, CSS and JavaScript. OpenSeadragon 6.1.1 and pdf-lib 1.17.1 are bundled with their licenses under `public/vendor/`.
- `public/app.js` starts the viewer. Native JavaScript modules share the active slide, presentation and saved set through `state.js`. No bundler is required.
- `public/deck.js` manages private drafts and snapshots. `session.js` handles live teaching and `export.js` builds PDFs.
- `tools/` contains the optional example downloader, synthetic generator and [standalone atlas tools](tools/atlas/README.md). `pixi run demo` regenerates the synthetic slide and resets its sample notes.
- `pixi run test` exercises startup ports and limits, Host checks, served paths and cache headers, library discovery, presentation permissions, isolation, expiry and demo backups using temporary files. Offline atlas tests cover inventory parsing, annotation conversion, download recovery and catalogue generation.
- `pixi run -e browser browser-test` tests startup, slide recovery, partial or malformed notes, search, collection and organism filters, drawing and pins, saved views, cache eviction, PDF page counts, private comments, the unsaved-work warning, independent presentations, and presenters stopping or reloading, with temporary slides on a separate local port. It uses Playwright Chromium or installed Google Chrome. If neither is installed, run `pixi run -e browser playwright install chromium` once.

## University hosting

Tessera has no user accounts, login pages, uploads or database. All admitted users can read the entire published collection, including annotation JSON. Use a separate deployment if courses need different access. A Moodle link works directly. Cross-origin iframe embedding is disabled.

1. Prepare slides offline with an administrator account. Copy the completed DZI, tile directory and optional notes to `public/slides/`. Publish the DZI last. Keep originals elsewhere. Remove any synthetic demo before publishing a real collection. The library is discovered on refresh.
2. Install the locked environment with `pixi install --locked -e production`. Give the service account read access only to the project and slide tree. Use a read-only mount for the slides if possible. Keep Pixi's runtime cache separate. Run one instance with `TESSERA_ORIGIN=https://tessera.example.edu pixi run -e production serve`, substituting the actual external origin. This environment omits slide preparation and browser testing tools. The application binds only to 127.0.0.1. The default port is 8770. If you set `TESSERA_PORT`, update the gateway upstream to match. An already provisioned environment can launch `python -B server.py` directly.
3. Put the **entire site** behind campus HTTPS and SSO on a dedicated host. Forward every route to Tessera, preserve the public Host and Origin, and prevent direct access to the backend. Do not mount the public folder separately. Keep the loopback interface isolated from untrusted local processes.
4. At the gateway, **strip all incoming X-Tessera-Presenter headers**. Permit POST on both `/live/` and `/live/{code}` only for instructors, setting `X-Tessera-Presenter: 1` from trusted university permissions. Forward the private `X-Session-Token` header unchanged and never log it. Other users only need GET and HEAD. Without this trusted signal presenting is denied. The local key is ignored in campus mode. The server trusts the gateway for identity and access.
5. Apply timeouts, rate limits and a 2,000,000-byte request limit at the gateway. Do not log request bodies, presenter secrets or sensitive slide names. The viewer disables Uvicorn access logs. Browser PDF and JSON downloads remain on the device.

Keep `tile_cache_seconds = 0` on shared computers. With a positive value, only published DZI descriptors and JPEG or PNG tiles receive `Cache-Control: private, max-age=N`. A browser may reuse them after logout or after a slide has been replaced, until the cached response expires. Enable this only for approved material and devices. Notes, live sessions, library metadata, configuration and application files retain `private, no-store`. Preserve these headers at the gateway.

Tessera explicitly starts one Uvicorn worker even if `WEB_CONCURRENCY` is set. Keep all live requests on the same instance because rooms are held in memory. The initial limits are 32 concurrent sessions, 500 pins of up to 2,000 characters, 1,000 strokes and 50,000 total points per snapshot. These are safeguards, not measured classroom capacity.

## Release checklist

- Run `pixi run test` and `pixi run -e browser browser-test`. Use `pixi run check-updates` to preview environment updates without changing the lock. Review upstream advisories for the bundled OpenSeadragon and pdf-lib files separately. Repeat after dependency changes and before each term.
- Verify that logged-out visitors cannot retrieve tiles, notes, live state or the library. Test instructor and student roles through the actual gateway, including logout.
- Check real scanner images, download permissions, PDF output and expected classroom load before rollout.
