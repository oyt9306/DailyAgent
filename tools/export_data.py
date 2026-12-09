#!/usr/bin/env python3
"""Export the DailyAgent data shown by explorer.html into compact JSON under data/.

Reads (never writes) the research tree:
  benchmark/v2/data/timelines_v21/u_*.json           longitudinal suite (5 users x 70 days)
  benchmark/v2/data/train_v2/rl/{train_4,dev_4}.parquet  delegation episode lists (train / dev)
  benchmark/v2/data/train_v2/delegation/{train,dev}/   the episode timelines those lists point to
  benchmark/v2/assets/**                              photos and their generation records

Writes:
  data/index.json                 users, lineages, legend, provenance summary
  data/users/<user_id>.json       one file per longitudinal user
  data/lineages/<lineage_id>.json one file per delegation lineage (all four branches)
  data/img/<sha16>.jpg            photos, longest side <= 640 px, JPEG q=78
  data/photo_provenance.json      per-photo generator and the record that states it

The held-out delegation set (data/delegation_holdout_v1) and all model outputs or run
transcripts are never read. The output is deterministic: inputs are visited in sorted
order, JSON is written with fixed separators, and image names are content hashes.

Usage:  python3 tools/export_data.py [--src RESEARCH_ROOT] [--no-photos]
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import logging
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from PIL import Image

logger = logging.getLogger("export_data")
PAGE = Path(__file__).resolve().parents[1]
WD = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
CHECKPOINT_MINUTE = 18 * 60  # check-in time when a record has no request_minute (runner/timeline_schema.py)
WINDOW_HOURS = 168
MAX_SIDE, JPEG_Q = 640, 78
BRANCHES = {"keep": "Keep", "unrelated": "Irrelevant update", "revoke": "Withdrawal", "regrant": "Return"}
EXCLUDE_IMAGES = {"42818314cadd0bac"}  # owner decision: no recorded generator, always a placeholder
FEATURED = "tb_7472a290"  # dev lineage drawn in the paper's overview figure
DEC_KEYS = ["resource", "workload", "family", "abilities", "ask_fields", "default_without_memory",
            "fallback_if_unseen", "ask_script", "after_answer", "correction", "shared_photo_id"]


def dump(path: Path, obj: Any) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    hit = re.search(r"(?<![\w.])/(?:home|data\d*|mnt|scratch|Users)/", txt)  # no absolute local paths in the page
    assert hit is None, f"{path}: contains an absolute path near {txt[max(0, hit.start() - 40):hit.end() + 40]!r}"
    path.write_text(txt + "\n", encoding="utf-8")
    return len(txt)


class Photos:
    """Resolves each attachment to a generation record and writes a downscaled JPEG."""

    def __init__(self, v2: Path, out: Path, enabled: bool) -> None:
        self.v2, self.out, self.enabled = v2, out, enabled
        self.by_sha: Dict[str, str] = {}
        self.dir_synthetic: Dict[str, str] = {}
        self.rows: Dict[str, Dict[str, str]] = {}
        for m in sorted(glob.glob(str(v2 / "assets/**/MANIFEST*.json"), recursive=True)):
            recs = json.loads(Path(m).read_text())
            for r in recs:
                if r.get("sha256") and r.get("model"):
                    self.by_sha[r["sha256"]] = f"{r['model']} ({os.path.relpath(m, v2)})"
            if Path(m).name == "MANIFEST.json" and recs and all(r.get("source_type") == "synthetic photo-style image" for r in recs):
                models = sorted({r.get("model", "?") for r in recs})
                self.dir_synthetic[str(Path(m).parent.resolve())] = f"{', '.join(models)} (directory manifest {os.path.relpath(m, v2)})"
        for r in json.loads((v2 / "data/daily/DAILY_PHOTOS.json").read_text())["photos"]:
            if r.get("sha256") and r.get("model"):
                self.by_sha[r["sha256"]] = f"{r['model']} (data/daily/DAILY_PHOTOS.json)"

    def _call_model(self, d: Path) -> Optional[str]:
        for c in sorted(d.glob("call*/call.json")):
            m = json.loads(c.read_text()).get("model")
            if m:
                return f"{m} ({os.path.relpath(c, self.v2)})"
        return None

    def provenance(self, src: Path, sha: str) -> Optional[str]:
        if sha in self.by_sha:
            return self.by_sha[sha]
        mm = re.match(r"(daily_d\d+_\d+)_", src.name)
        hit = self._call_model(src.parent / "work" / mm.group(1)) if mm else self._call_model(src.parent)
        return hit or self.dir_synthetic.get(str(src.parent.resolve()))

    def get(self, rel: Optional[str]) -> Optional[str]:
        """Return 'img/<name>.jpg', '' for a placeholder, or None when there is no attachment."""
        if not rel:
            return None
        src = (self.v2 / rel).resolve()
        raw = src.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        name = sha[:16] + ".jpg"
        prov = None if sha[:16] in EXCLUDE_IMAGES else self.provenance(src, sha)
        self.rows[name] = {"source": os.path.normpath(rel), "generator": prov or "UNKNOWN",
                           "included": "yes" if (prov and self.enabled) else "placeholder"}
        if not (prov and self.enabled):
            return ""
        dst = self.out / name
        if not dst.exists():
            im = Image.open(src).convert("RGB")
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
            im.save(dst, "JPEG", quality=JPEG_Q, optimize=True)
        return "img/" + name


def days_of(start: str, n_days: int, first: int) -> List[Dict[str, Any]]:
    s = date.fromisoformat(start)
    return [{"d": k, "date": (s + timedelta(days=k)).isoformat(), "wd": WD[(s + timedelta(days=k)).weekday()]}
            for k in range(min(first, 0), n_days)]


def event(e: Dict[str, Any], photos: Photos) -> Dict[str, Any]:
    kind = e.get("kind") or ("daily_record" if "_dl_" in e["id"] else None)
    out = {"id": e["id"], "d": e["day"], "m": e["minute"], "s": e["source"], "t": e["text"]}
    if kind:
        out["k"] = kind
    img = photos.get((e.get("attachment") or {}).get("path"))
    if img is not None:
        out["img"] = img
    for src, dst in (("interpreted_fact", "f"), ("transcript", "tr")):
        if e.get(src):
            out[dst] = e[src]
    return out


def decision(d: Dict[str, Any], gold: Dict[str, Any], variants: List[Dict[str, Any]], photos: Photos) -> Dict[str, Any]:
    out = {"id": d["id"], "d": d["day"], "m": d.get("request_minute", CHECKPOINT_MINUTE), "request": d["request"],
           "options": d.get("option_meanings") or {o: "" for o in d.get("options", [])}, "gold": gold}
    out.update({k: d[k] for k in DEC_KEYS if d.get(k) not in (None, [], {})})
    vs = []
    for v in variants:
        row = {"id": v["variant_id"], "event": v["event_id"], "t": v.get("b_text"), "gold": v["gold_b"]}
        img = photos.get((v.get("b_attachment") or {}).get("path"))
        if img is not None:
            row["img"] = img
        if v.get("b_interpreted_fact"):
            row["f"] = v["b_interpreted_fact"]
        vs.append(row)
    if vs:
        out["variants"] = vs
    return out


def checkins(t: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [{"d": r["day"], "m": r.get("request_minute", CHECKPOINT_MINUTE), "request": r["request"],
             "target": r["target"], "value": r["value"]} for r in t["routines"]]


def export_users(v2: Path, photos: Photos) -> List[Dict[str, Any]]:
    idx = []
    for f in sorted((v2 / "data/timelines_v21").glob("u_*.json")):
        t = json.loads(f.read_text())
        evs = [event(e, photos) for e in sorted(t["events"], key=lambda e: (e["day"], e["minute"], e["id"]))]
        decs = [decision(d, t["gold"][d["id"]], [v for v in t["variants"] if v["decision_id"] == d["id"]], photos)
                for d in sorted(t["decisions"], key=lambda d: (d["day"], d.get("request_minute", 0), d["id"]))]
        rec = {"id": t["user_id"], "persona": t["persona"], "calendar_start": t["calendar_start"],
               "timezone": t["timezone"], "n_days": t["n_days"], "window_hours": WINDOW_HOURS,
               "days": days_of(t["calendar_start"], t["n_days"], min(e["d"] for e in evs)),
               "events": evs, "checkins": checkins(t), "decisions": decs}
        size = dump(PAGE / f"data/users/{t['user_id']}.json", rec)
        idx.append({"id": t["user_id"], "persona": t["persona"], "file": f"data/users/{t['user_id']}.json",
                    "n_days": t["n_days"], "n_events": len(evs), "n_decisions": len(decs),
                    "n_variants": sum(len(d.get("variants", [])) for d in decs),
                    "n_photos": sum(1 for e in evs if "img" in e), "bytes": size})
    return idx


def episode_paths(v2: Path) -> Dict[str, List[Path]]:
    out: Dict[str, List[Path]] = {}
    for split, pq in (("train", "train_4"), ("dev", "dev_4")):
        df = pd.read_parquet(v2 / f"data/train_v2/rl/{pq}.parquet")
        rel = sorted({x["episode_job"]["path"].split("benchmark/v2/", 1)[1] for x in df["extra_info"]})
        assert all("holdout" not in r and f"/delegation/{split}/" in r for r in rel), "unexpected episode path"
        out[split] = [v2 / r for r in rel]
    return out


def export_lineages(v2: Path, photos: Photos) -> List[Dict[str, Any]]:
    idx = []
    for split, paths in episode_paths(v2).items():
        groups: Dict[str, Dict[str, Dict[str, Any]]] = {}
        for p in paths:
            t = json.loads(p.read_text())
            groups.setdefault(t["meta"]["source_user"], {})[t["meta"]["episode"]["branch"]] = t
        for lid in sorted(groups):
            br = groups[lid]
            assert set(br) == set(BRANCHES), f"{lid}: branches {sorted(br)}"
            keep_keys = {(e["day"], e["minute"], e["text"]) for e in br["keep"]["events"]}
            first, ep = br["keep"], br["keep"]["meta"]["episode"]
            rec = {"id": lid, "split": split, "lineage": ep["lineage"], "domain": ep["domain"], "persona": first["persona"],
                   "calendar_start": first["calendar_start"], "timezone": first["timezone"], "n_days": first["n_days"],
                   "window_hours": WINDOW_HOURS, "days": days_of(first["calendar_start"], first["n_days"], 0), "branches": {}}
            for b in BRANCHES:
                t = br[b]
                ivs = {i["event_id"]: i["type"] for i in t["meta"]["interventions"] if i.get("event_id")}
                evs = []
                for e in sorted(t["events"], key=lambda e: (e["day"], e["minute"], e["id"])):
                    row = event(e, photos)
                    if e["id"] in ivs:
                        row["iv"] = ivs[e["id"]]
                    if b != "keep" and (e["day"], e["minute"], e["text"]) not in keep_keys:
                        row["diff"] = 1  # record that differs from the keep branch
                    evs.append(row)
                decs = []
                for d in sorted(t["decisions"], key=lambda d: d["day"]):
                    row = decision(d, t["gold"][d["id"]], [], photos)
                    tm = d.get("train_meta", {})
                    row["meta"] = {k: tm[k] for k in ("gap_last_switch_days", "evidence_carried") if k in tm}
                    decs.append(row)
                rec["branches"][b] = {"label": BRANCHES[b], "events": evs, "checkins": checkins(t), "decisions": decs}
            size = dump(PAGE / f"data/lineages/{lid}.json", rec)
            idx.append({"id": lid, "split": split, "domain": ep["domain"], "persona": first["persona"],
                        "file": f"data/lineages/{lid}.json", "featured": lid == FEATURED, "bytes": size})
    return idx


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default=str(PAGE.parent), help="research root containing benchmark/v2")
    ap.add_argument("--no-photos", action="store_true", help="export placeholders instead of photos")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    v2 = Path(a.src) / "benchmark/v2"
    img_dir = PAGE / "data/img"
    img_dir.mkdir(parents=True, exist_ok=True)
    photos = Photos(v2, img_dir, enabled=not a.no_photos)
    users = export_users(v2, photos)
    lineages = export_lineages(v2, photos)
    for stale in sorted(img_dir.glob("*.jpg")):  # keep only images referenced by this export
        if photos.rows.get(stale.name, {}).get("included") != "yes":
            stale.unlink()
    for sub, keep in (("users", {u["id"] for u in users}), ("lineages", {x["id"] for x in lineages})):
        for f in sorted((PAGE / "data" / sub).glob("*.json")):
            if f.stem not in keep:
                f.unlink()
    rows = [dict(file=k, **v) for k, v in sorted(photos.rows.items())]
    dump(PAGE / "data/photo_provenance.json", rows)
    dump(PAGE / "data/index.json", {
        "title": "DailyAgent", "longitudinal_source": "timelines_v21", "delegation_source": "train_v2 (train_4 / dev_4)",
        "window_hours": WINDOW_HOURS, "checkpoint_minute": CHECKPOINT_MINUTE, "branches": BRANCHES,
        "users": users, "lineages": lineages,
        "photos": {"n": len(rows), "included": sum(r["included"] == "yes" for r in rows), "max_side": MAX_SIDE}})
    logger.info("users %d, lineages %d (train %d, dev %d), photos %d included / %d",
                len(users), len(lineages), sum(x["split"] == "train" for x in lineages),
                sum(x["split"] == "dev" for x in lineages), sum(r["included"] == "yes" for r in rows), len(rows))


if __name__ == "__main__":
    main()
