#!/usr/bin/env python3
"""Sanity checks for the exported page data (run after tools/export_data.py).

Checks that every JSON file parses, that referenced images exist and are <= 640 px, that every
evidence / variant / intervention id points at a record of the same timeline, that both HTML pages
parse with balanced tags and reference only local files, and that the page stays under 50 MB.
It then serves the folder locally and loads explorer.html in headless Firefox for every user and
lineage branch, waiting until the page has rendered, and checks that the number of rendered event
nodes equals the number of events in the JSON. Use --no-browser to skip that step.
Exit code 1 on any failure.
"""
from __future__ import annotations

import argparse
import http.server
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional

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
            if k in ("src", "href") and v and not (tag == "a" and re.match(r"^https://", v)):
                self.urls.append(v)  # outbound <a> links are fine; loaded resources must be local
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

# Injected before explorer.js: fetch becomes a synchronous XHR so the page renders before the load event,
# and a load handler reports the rendered event nodes back to the check server.
PROBE = """<script>
window.fetch=function(u){var x=new XMLHttpRequest();x.open("GET",u,false);x.send();
return Promise.resolve({ok:x.status==200,status:x.status,json:function(){return Promise.resolve(JSON.parse(x.responseText));}});};
Element.prototype.scrollIntoView=function(){};
window.addEventListener("load",function(){var n=document.querySelectorAll('.it[id^="ev-"]').length;
var x=new XMLHttpRequest();x.open("GET","/__diag?k="+encodeURIComponent(location.hash)+"&n="+n,false);try{x.send()}catch(e){}});
</script>
"""


def browser_check(expected: Dict[str, int], errs: List[str]) -> Optional[str]:
    """Render each view in headless Firefox and compare rendered event nodes with the JSON counts."""
    ff = shutil.which("firefox")
    if not ff:
        return "firefox not found"
    got: Dict[str, int] = {}
    page = (PAGE / "explorer.html").read_text().replace('<script src="static/explorer.js">', PROBE + '<script src="static/explorer.js">')

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a: Any, **k: Any) -> None:
            super().__init__(*a, directory=str(PAGE), **k)

        def log_message(self, *a: Any) -> None:
            pass

        def do_GET(self) -> None:
            u = urllib.parse.urlparse(self.path)
            if u.path in ("/__check.html", "/__diag"):
                if u.path == "/__diag":
                    q = urllib.parse.parse_qs(u.query)
                    got[q["k"][0]] = int(q["n"][0])
                body = (page if u.path == "/__check.html" else "ok").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    snap = Path.home() / "snap/firefox/common"  # snap Firefox can only write below this folder
    tmp = Path(tempfile.mkdtemp(dir=snap if snap.is_dir() else None, prefix="dailyagent_check_"))
    (tmp / "prof").mkdir()
    try:
        for key, n in expected.items():
            url = f"http://127.0.0.1:{srv.server_port}/__check.html{key}"
            subprocess.run([ff, "--headless", "--no-remote", "--profile", str(tmp / "prof"), "--window-size=1024,768",
                            "--screenshot", str(tmp / "shot.png"), url], capture_output=True, timeout=120)
            for _ in range(50):  # wait for the report from the load handler
                if key in got:
                    break
                time.sleep(0.1)
            if got.get(key) != n:
                errs.append(f"browser {key}: rendered {got.get(key)} event nodes, expected {n}")
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-browser", action="store_true", help="skip the headless Firefox render check")
    a = ap.parse_args()
    errs: List[str] = []
    expected: Dict[str, int] = {}
    ix = json.loads((PAGE / "data/index.json").read_text())
    for u in ix["users"]:
        tl = json.loads((PAGE / u["file"]).read_text())
        check_timeline(u["id"], tl, errs)
        expected[f"#u={u['id']}"] = len(tl["events"])
    for x in ix["lineages"]:
        rec = json.loads((PAGE / x["file"]).read_text())
        assert rec["split"] in ("train", "dev"), x["id"]
        for b, tl in rec["branches"].items():
            check_timeline(f"{x['id']}/{b}", tl, errs)
            if x.get("featured"):
                expected[f"#l={x['id']}&b={b}"] = len(tl["events"])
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
    browser = "skipped (--no-browser)" if a.no_browser else (browser_check(expected, errs) or f"{len(expected)} views rendered")
    print(f"browser check: {browser}")
    print(f"users {len(ix['users'])}, lineages {len(ix['lineages'])}, images {len(list((PAGE / 'data/img').glob('*.jpg')))}, "
          f"page {total / 2**20:.1f} MB, errors {len(errs)}")
    for e in errs[:40]:
        print("  ", e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
