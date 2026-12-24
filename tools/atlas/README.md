# Standalone atlas preparation

The tools use the Pixi preparation environment. Neither imports the viewer or
starts a server. Run one builder at a time per output directory.

## Build the 30-slide pilot

From the checkout on the download machine, use a separate writable directory
outside the repository. No inventory run is needed. Install the locked
environment and start with one slide per collection.

```sh
pixi install --locked
pixi run dataset-pilot --output ../atlas-pilot --per-collection 1
```

After checking the three slides, expand to all 30 in the same directory.
This command also works from scratch.

```sh
pixi run dataset-pilot --output ../atlas-pilot
```

| Collection | Selection | Teaching annotations |
| --- | --- | --- |
| Human Protein Atlas (HD) | Six normal and four cancer H&E sections at original pyramid resolution | Arrow tips and centers of regions or sections |
| Human Protein Atlas | Ten IHC images covering GAPDH, EGFR, PAX8, VWF and MKI67 | Marker and tissue in the title. No source pins |
| Mouse Histology | Ten transverse Kaufman sections with age in the title | Anatomical descriptions from the point tables |

The [fixed selection](pilot.csv) identifies the source pages, images and
annotation files. Human IHC and mouse images are converted with libvips
to JPEG Deep Zoom, preserving aspect ratio with a maximum long edge of
8,192 pixels and no enlargement. Mouse coordinates scale with the output
dimensions. The original HPA annotations are simplified to labelled points.
Check their visual alignment before classroom use.

**Allow several hours** for the complete run. The HD subset alone has
170,663 tiles. The builder uses up to four concurrent tile transfers and
pauses between requests. Rerun the same command after interruption.
Completed slides and downloaded HD tiles are reused. An interrupted individual
file starts again. Use a fresh directory if the selection changes.

- `slides/` contains the Deep Zoom pyramids and per-slide JSON files.
- `library.csv` contains the seven public catalogue fields, written after the
  selected batch completes. A smaller run cannot shrink a larger catalogue.
- `pilot-manifest.csv` preserves the full selection and source URLs for attribution.
- `work/` stores original files and metadata for recovery. Keep it private.

Check `du -sh ../atlas-pilot/slides` and count descriptors with
`find ../atlas-pilot/slides -name '*.dzi' | wc -l`. Expect 3 or 30.
To use the result in a **fresh** Tessera installation, copy the contents of
`slides/` to `public/slides/` and place `library.csv` at the checkout root.
For an existing installation, review IDs and merge the catalogue rows first.
Do not overwrite a local catalogue or publish the work directory.

### Attribution

Keep the source links with the dataset and provide credits to users.
The viewer does not display the generic source field in the JSON files.
Credit the [Human Protein Atlas](https://www.proteinatlas.org/about/licence)
and [Uhlén et al.](https://doi.org/10.1126/science.1260419) for human images,
and the [eHistology Kaufman Atlas team](https://doi.org/10.1093/gigascience/gix131)
and the individual Edinburgh DataShare DOIs for mouse images and terms.
Both sources describe [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
licensing. Retain the conversion and annotation changes described above and
check source-specific conditions before redistributing.

## Optional metadata inventory

Run from the Tessera checkout on the machine preparing the dataset.

```sh
pixi run dataset-inventory
```

This command reads public metadata only. It writes candidate CSVs and cached
source metadata under `.pixi/atlas-inventory/`, outside the served directory.
It never changes `library.csv`, slides or a running server. The viewer does
not need these tools, their cache or network access to the source sites.

Use one source at a time to retry or explore individual datasets.

```sh
pixi run dataset-inventory --source dictionary
pixi run dataset-inventory --source ihc --genes ENSG00000111640 ENSG00000146648
pixi run dataset-inventory --source mouse
```

- **dictionary.csv** lists non-multiplex Deep Zoom images from the
  [HPA Dictionary](https://www.proteinatlas.org/learn/dictionary).
  Dimensions and tile counts cover the full pyramid. Annotation groups
  count SVG elements marked as annotations. They may include multiple
  views or shapes and require review before conversion to pins.
- **ihc.csv** lists unique tissue and cancer sample image URLs from the
  [HPA gene XML](https://www.proteinatlas.org/about/help). The default
  gene is GAPDH for discovery. A new run replaces this list with the
  requested genes. XML is processed in memory. Patient fields are omitted.
- **mouse.csv** lists candidate numbered Kaufman plates from DataCite,
  excluding supplemental plates. Follow the DOI to the Edinburgh DataShare
  record for files and terms. A DOI alone does not verify usable pixels or
  annotation coordinates. See the [dataset paper](https://doi.org/10.1093/gigascience/gix131).

Empty fields indicate unknown values. No collection quotas are applied.
The dictionary and DataCite responses are cached between runs. To refresh
them, move the cache directory aside before rerunning. The HPA dictionary
markup and metadata endpoints may change. Check counts before using a new
inventory. Review [HPA attribution and third-party terms](https://www.proteinatlas.org/about/licence)
and each dataset's licence before publishing any images.
