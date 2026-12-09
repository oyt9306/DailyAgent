# Licence and provenance notes

Status: **no release licence has been chosen yet.** The paper draft still marks asset licences and release permissions as open. The owner must decide before this page is made public.

## Photos (`data/img/`)

The page uses only photos attached to records of the five longitudinal timelines. These are the same 316 unique images the internal viewer already shows. The delegation episodes (train and dev) have no attachments.

`tools/export_data.py` includes a photo only when a generation record names the image model that made it. Every decision is listed in `data/photo_provenance.json`.

| Count | Generator | Basis |
|------:|-----------|-------|
| 208 | gpt-image-2.5-sunburst-2026-09-08 | sha256 match in the daily-photo registry (205), per-call record `call.json` (2), asset manifest (1) |
| 101 | google/gemini-nano-banana-2.1 | sha256 match in an asset `MANIFEST.json` (`source_type: synthetic photo-style image`) |
| 2 | google/gemini-nano-banana-2.1 | directory-level manifest only (`assets/weekly_mm`, where every entry is synthetic). The file hash is not listed, probably because the image was edited after the manifest was written. |
| 1 | base gpt-image-2.5-sunburst, edit google/gemini-nano-banana-2.1 | asset manifest |
| **4** | **unknown, shown as placeholders** | daily photos reused from earlier smoke-test assets, with no generation record |

The four placeholders are:
- `assets/daily_mm/daily_d05_0780_29e630a0afa8.png`
- `assets/daily_mm/daily_d13_0810_c1611584e938.png`
- `assets/daily_mm/daily_d46_0765_42818314cadd.png`
- `assets/daily_mm/daily_d66_0780_b801c97adf47.png`

The registry names their sources as smoke-test files, and one source lies outside the benchmark tree. If the owner confirms that these are generated, add their records and re-export.

Open points for the owner:
1. Check that the terms of both image services allow redistribution of their outputs under the licence chosen for the dataset.
2. Decide whether the two directory-level images should be kept.
3. Choose a dataset licence and state it on the page and in the README.

To publish without any photos, run `python3 tools/export_data.py --no-photos`. Every photo then becomes a placeholder.

## Text

The personas, records, requests and reference actions are authored for the benchmark. Some distractor records were written with an LLM, according to the timeline metadata. All users are fictional.

The training-data folder `ATTRIBUTION.csv` lists COCO images under CC BY 2.0 and CC BY-SA 2.0. None of them is used by the exported train and dev episodes, so none is included here.

## Paper figures (`static/fig/`)

The figures are rendered from the paper's own PDF figures, which the authors made. They fall under the same licence as the paper.
