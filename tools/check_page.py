#!/usr/bin/env python3
"""Sanity checks for the exported page data (run after tools/export_data.py).

Checks that every JSON file parses, that referenced images exist and are <= 640 px, that every
evidence / variant / intervention id points at a record of the same timeline, that both HTML pages
parse with balanced tags and reference only local files, and that the page stays under 50 MB.
Exit code 1 on any failure.
"""
from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image

PAGE = Path(__file__).resolve().parents[1]
VOID = {"meta", "link", "img", "br", "input", "hr", "source", "path", "circle", "ellipse", "rect"}


class Balance(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stack: List[str] = []
        self.errors: List[str] = []
        self.urls: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Any]) -> None:
        for k, v in attrs:
            if k in ("src", "href") and v:
                self.urls.append(v)
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}> (open: {self.stack[-3:]})")
        else:
            self.stack.pop()


def check_timeline(name: str, tl: Dict[str, Any], errs: List[str]) -> None:
    ids = {e["id"] for e in tl["events"]}
    for e in tl["events"]:
        if e.get("img") and not (PAGE / "data" / e["img"]).exists():
            errs.append(f"{name}: missing image {e['img']}")
    for d in tl["decisions"]:
        golds = [d["gold"], *(d.get("after_answer") or {}).values(), *[v["gold"] for v in d.get("variants", [])]]
        if d.get("correction"):
            golds += [d["correction"]["pre_gold"], *d["correction"].get("gold_final", {}).values()]
            if d["correction"]["event_id"] not in ids:
                errs.append(f"{name}/{d['id']}: correction event missing")
        for g in golds:
            for eid in g.get("evidence", []):
                if eid not in ids:
                    errs.append(f"{name}/{d['id']}: evidence {eid} not in timeline")
        for v in d.get("variants", []):
            if v["event"] not in ids:
                errs.append(f"{name}/{d['id']}: variant edits unknown record {v['event']}")
            if v.get("img") and not (PAGE / "data" / v["img"]).exists():
                errs.append(f"{name}: missing image {v['img']}")


def main() -> int:
    errs: List[str] = []
    ix = json.loads((PAGE / "data/index.json").read_text())
    for u in ix["users"]:
        check_timeline(u["id"], json.loads((PAGE / u["file"]).read_text()), errs)
    for x in ix["lineages"]:
        rec = json.loads((PAGE / x["file"]).read_text())
        assert rec["split"] in ("train", "dev"), x["id"]
        for b, tl in rec["branches"].items():
            check_timeline(f"{x['id']}/{b}", tl, errs)
    for f in sorted((PAGE / "data/img").glob("*.jpg")):
        w, h = Image.open(f).size
        if max(w, h) > 640:
            errs.append(f"{f.name}: {w}x{h} > 640")
    for page in ("index.html", "explorer.html"):
        p = Balance()
        p.feed((PAGE / page).read_text())
        errs += [f"{page}: {e}" for e in p.errors] + ([f"{page}: unclosed {p.stack}"] if p.stack else [])
        for u in p.urls:
            if re.match(r"^(https?:)?//", u):
                errs.append(f"{page}: external reference {u}")
            elif not u.startswith(("#", "data:")) and not (PAGE / u.split("#")[0]).exists():
                errs.append(f"{page}: missing local file {u}")
    total = sum(f.stat().st_size for f in PAGE.rglob("*") if f.is_file() and ".git" not in f.parts)
    if total > 50 * 2**20:
        errs.append(f"page size {total / 2**20:.1f} MB > 50 MB")
    print(f"users {len(ix['users'])}, lineages {len(ix['lineages'])}, images {len(list((PAGE / 'data/img').glob('*.jpg')))}, "
          f"page {total / 2**20:.1f} MB, errors {len(errs)}")
    for e in errs[:40]:
        print("  ", e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
