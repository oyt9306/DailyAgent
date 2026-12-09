# DailyAgent project page

This is the static project page for **DailyAgent: Do Personal Agents Change Only What Changed?**, which is under anonymous review. The page has no build step and no external network dependencies.

- `index.html`: the overview page, with the TL;DR, abstract, figures, key results and a BibTeX placeholder.
- `explorer.html`: the data explorer, for the five longitudinal users and the 40 train/dev delegation lineages.
- `static/`: shared CSS, the explorer script, and the paper figures rendered to PNG (`static/fig/`). Replace `static/fig/overview.png` to swap Figure 1.
- `data/`: the JSON and photos written by `tools/export_data.py`.
- `tools/export_data.py`: rebuilds `data/` from the research tree.
- `tools/check_page.py`: checks the exported data and both HTML pages, and renders the explorer in headless Firefox to confirm that every event appears (`--no-browser` skips this).
- `LICENSE_NOTES.md`: photo provenance, plus the open licence questions.

## Local preview

```bash
python -m http.server 8000
# open http://localhost:8000/  and  http://localhost:8000/explorer.html
```

The explorer loads `data/*.json` with `fetch`, so it must be served over HTTP. Opening it with `file://` will not work.

## Rebuilding the data

You need Python 3.10 or newer, with `pandas`, `pyarrow` and `Pillow`. Run the scripts from this folder:

```bash
python3 tools/export_data.py --src <research-root>   # the folder that contains benchmark/v2
python3 tools/check_page.py
```

The default `--src` is the parent folder of this repository. The export is deterministic: inputs are read in sorted order, the JSON uses fixed separators, and photos are named by content hash. Running it twice gives byte-identical files. Add `--no-photos` to replace every photo with a placeholder.

The export reads these inputs:

| Suite | Source |
|-------|--------|
| Longitudinal | `benchmark/v2/data/timelines_v21/u_*.json` (the paper's source, matching the Hugging Face release): 5 users, 70 days, 280 decisions, 367 single-record variants |
| Delegation | `benchmark/v2/data/train_v2/rl/{train_4,dev_4}.parquet` lists the episodes. The episodes themselves are in `benchmark/v2/data/train_v2/delegation/{train,dev}/`: 32 + 8 lineages, 4 branches each. |
| Photos | `benchmark/v2/assets/**`, downscaled to at most 640 px as JPEG (quality 78). Each photo is included only when a generation record exists (see `LICENSE_NOTES.md`). |

These are **not** read or exported:
- the held-out delegation set (`delegation_holdout_v1`);
- model outputs, run transcripts and evaluation results.

### Data format

`data/index.json` lists the users and lineages, with the file, persona and counts for each. Each timeline holds:

- `days`: `{d, date, wd}` for every day index (negative indices are the pre-history before day 0).
- `events`: the raw records. `d` is the day and `m` the minute of the day. `s` is the source: `user`, `public`, `untrusted`, `other_account` or `assistant`. `t` is the text. The optional fields are:
  - `k`: `daily_record` or `daily_photo`;
  - `img`: the photo path, where `""` means a placeholder;
  - `f`: the interpreted fact or caption;
  - `tr`: a transcript;
  - for delegation only, `iv` (the scripted intervention type) and `diff` (the record differs from the keep branch).
- `checkins`: routine check-in requests `{d, m, request, target, value}`.
- `decisions`: `{id, d, m, request, options{code: meaning}, ask_fields, gold{kind, value, evidence}, ...}`. The optional fields are `ask_script` (the scripted reply), `after_answer` (the reference after that reply), `correction` and `variants` (the longitudinal single-record edits, each with its own reference). Delegation decisions also carry `meta.evidence_carried`.

Lineage files hold one such timeline per branch under `branches.{keep, unrelated, revoke, regrant}`. The page labels these Keep, Irrelevant update, Withdrawal and Return.

The 168-hour window in the explorer follows the benchmark simulator. A record is readable at a decision if it lies 0 to 168 hours before the decision's time, inclusive. Check-ins and decisions take place at 18:00.

The explorer state is kept in the URL hash, so a view can be shared. Examples:
- `explorer.html#u=u_eunji`
- `explorer.html#l=tb_7472a290&b=revoke&dec=tb_7472a290_k02&win=1`, the dev lineage drawn in Figure 1, on the withdrawal branch with the day-20 window shown.

## GitHub Pages

Go to Settings, then Pages, then Build and deployment. Set Source to "Deploy from a branch", Branch to `main` and Folder to `/ (root)`. The `.nojekyll` file makes Pages serve the files as they are.

## Licence

The data is released under CC BY 4.0. All images are AI-generated (see `LICENSE_NOTES.md`).

## Anonymity

The page carries no author names, affiliations or e-mail addresses. Keep it that way while the paper is under review. Before publishing, also check the repository owner name and the commit metadata, which are separate from the page content.
