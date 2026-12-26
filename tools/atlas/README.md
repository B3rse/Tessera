# Teaching atlas

Run these commands from the Tessera checkout on the machine that stores the data.
The builder uses the Pixi preparation environment. A running viewer, a database
and a prior inventory run are unnecessary.

## Choose a build

| Command | Slides | Destination |
| --- | ---: | --- |
| `pixi run atlas` or `pixi run atlas sample` | 11 | The checkout's `slides/` |
| `pixi run atlas full --per-collection 1` | 3 | Separate `../atlas-full/` |
| `pixi run atlas full --per-collection 10` | 30 | Same directory, larger trial |
| `pixi run atlas full` | 1,000 | Same directory, complete selection |

Add `--plan` to any command to check counts without contacting image hosts.
Only `full` accepts `--output` and `--per-collection`. The latter selects the
first N slides in manifest order from each collection, up to its available
count. The limit applies to collections, independently of the `category`
field (such as Normal or Cancer).

The two editions can be built independently. Five source images appear in
both at different resolutions. The sample also uses one kidney image twice,
giving 1,005 distinct source images across the two manifests.

### Sample

The [sample manifest](sample.csv) lists ten normal H&E specimens through Deep
Zoom level 12 and a second kidney view through level 14. The latter is
10,956 × 10,732 pixels. These reduced views use about 50 MiB of image data.
Existing slide descriptors are skipped. If a sample has notes but no descriptor,
the build stops before downloading. Back up the notes outside the slide folder
and move them aside before retrying.
The synthetic demo stays in place, so
remove only `demo.dzi`, `demo.json` and the `demo_files/` directory from
`slides/` if you no longer want it.

After downloading, the builder creates `library.csv` in the checkout from the
first seven columns of [sample.csv](sample.csv). If a catalogue already exists,
it stays unchanged. Add any missing sample rows using those seven columns
to enable their filters.

### Full

The [fixed manifest](full.csv) records a source page or DOI, image URL and
available annotation endpoint per slide. It contains no local paths or patient
fields. Counts describe the selection. Remote files can change.

| Collection | Selection | Processing |
| --- | --- | --- |
| Human Protein Atlas (HD) | 30 normal and 20 cancer H&E sections | Original JPEG pyramid. Arrows become pins at the tips and regions become pins at their centers. |
| Human Protein Atlas | 650 IHC images across ten protein markers | Tissue and marker in the title. No anatomical pins. |
| Mouse Histology | 300 developmental sections from the Kaufman Atlas | Point labels from the terms tables where present. Coordinates scale with the image. |

IHC and mouse images are tiled with libvips as JPEG pyramids. The longest side
is capped at 8,192 pixels without enlargement. A table with no points yields
an empty pin layer. Inspect annotation placement before using a slide in class.

**Plan for several days.** The 50 HD pyramids alone have 2,945,547 tiles.
Even the configured ceiling of 16 new tile requests per second implies over
51 hours before network and filesystem delays. Check available space and
file quotas, the source sites' download guidance and any institutional limits.
The 30-slide trial used about 2.1 GiB for slides and 608 MiB for working
files on one test filesystem. A full-size build has not yet been measured.

Run one builder per output directory. For example, on a server with tmux:

```sh
pixi install --locked
pixi run atlas full --plan
tmux new -s tessera-atlas
```

Inside tmux, start the build with `pixi run atlas full`. Detach with Ctrl+B
then D. Reattach with `tmux attach -t tessera-atlas`.
To resume after an interruption, repeat the same build command. The builder
skips completed descriptors, reuses downloaded HD tiles and cached originals,
and retries interrupted files from the start. Never edit a build in progress.
Use an empty directory for a different manifest. A smaller selection cannot
shrink an existing build.

## Verify and publish

Set `dataset` to the chosen output directory. Check for the final Ready
message, then compare the descriptor count with the planned slide count.

```sh
dataset=../atlas-full
find "$dataset/slides" -name '*.dzi' | wc -l
du -sh "$dataset/slides" "$dataset/work"
```

The full builder reads [full.csv](full.csv) for both the complete manifest
and the selected catalogue. For example, a 30-slide trial produces:

```text
atlas-full/
├── atlas-manifest.csv   Copy of all 1,000 source rows, saved at the start
├── library.csv          Seven viewer fields for the 30 selected slides
├── slides/              Descriptors, tile pyramids and teaching notes
└── work/                Cached originals and annotation files
```

| Path | Viewer | Full builder |
| --- | --- | --- |
| `slides/` | Required | Reuses completed slides and downloaded HD tiles |
| `library.csv` | Optional, recommended for titles and filters | Regenerated when the selected batch completes |
| `atlas-manifest.csv` | Unused | Keep for attribution and to verify the source list on resume |
| `work/` | Unused | Keep to avoid downloading cached inputs again |

Keep custom catalogue edits in a separate deployment copy. Keep the manifest
and cache outside the web root.

After the build finishes, serve it directly without copying tiles. From
the checkout, with `dataset` set as above, run

```sh
TESSERA_LIBRARY="$(cd "$dataset" && pwd -P)" pixi run start
```

Multiple instances can use the same [external library](../../README.md#external-library)
read-only. Only the slide files and public catalogue fields are exposed.
Keep the build outside the web root and finish any rebuild before serving it.

See [Add a collection](../../README.md#add-a-collection) for details.

## Credits and reuse

Retain the source links, credit the creators and describe any changes when
sharing material. Each notes file names its source and licence, here
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), in a `credit` entry.
The viewer links both, and PDF exports print them. Notes exports keep the
entry. Standalone copies also need credits. The cited licences apply to the
source material separately from Tessera's code.

- **Human Protein Atlas.** [Histology dictionary](https://www.proteinatlas.org/learn/dictionary)
  and [tissue images](https://www.proteinatlas.org/tissue).
  Uhlén et al., *Tissue-based map of the human proteome*, Science (2015),
  [doi:10.1126/science.1260419](https://doi.org/10.1126/science.1260419).
  Cite the specific image or entry in the manifest and check the
  [HPA citation guidelines and third-party conditions](https://www.proteinatlas.org/about/licence).
- **eHistology, Kaufman Atlas of Mouse Development.** Baldock et al.,
  *eHistology image and annotation data from the Kaufman Atlas of Mouse
  Development*, GigaScience (2018),
  [doi:10.1093/gigascience/gix131](https://doi.org/10.1093/gigascience/gix131).
  Each mouse row links to its individual Edinburgh DataShare DOI.
  Credit that record when sharing a slide.

## Optional source research

`pixi run atlas-inventory` surveys public metadata without fetching image
pixels. It writes cached metadata and candidate CSVs under the Git-ignored
`.pixi/atlas-inventory/`. Use `--source dictionary`, `--source mouse`, or
`--source ihc --genes ENSG00000111640 ENSG00000146648` to narrow the survey.
The default IHC survey uses GAPDH. This utility does not change the pinned
manifests, the live catalogue or either build.
