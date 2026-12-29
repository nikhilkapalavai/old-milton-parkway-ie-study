"""Extract GDOT's Synchro / HCM 6th reports from the scanned concept report.

The approved concept report for PI 0017187 is a 680-page, 75 MB PDF. Pages 142-404 include 54 Synchro
reports (7 signals x opening/design year x no-build/build x AM/PM, minus the two opening-year build
reports for Cotton Creek, which GDOT did not include) stored as images. This script OCRs
them and writes two tidy tables:

    data/synchro_lane_groups.csv   one row per movement
    data/synchro_phases.csv        one row per signal phase

Every report carries redundant arithmetic (v/c = volume / capacity, delay = d1 + d2 + d3, phase
durations that must fill the ring). `verify` uses it to catch OCR errors.

Usage:
    pip install -e .[extract]
    python scripts/extract_synchro.py --pdf concept.pdf --cache ocr_cache [--workers 6]

The PDF is public but too large to commit. Download it from GDOT's GeoPI page:
https://www.dot.ga.gov/applications/geopi/Pages/Dashboard.aspx?ProjectId=0017187
"""

from __future__ import annotations

import argparse
import io
import json
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"
PAGES = [*range(142, 150), *range(180, 187), *range(249, 258), *range(292, 301), *range(329, 338),
         *range(364, 372), *range(396, 405)]
SIGNALS = {"9": "north_point", "14": "cotton_creek", "23": "vista_forest", "28": "park_bridge",
           "31": "parkview", "34": "state_bridge", "37": "kimball_bridge"}
MOVEMENTS = "EBU EBL EBT EBR WBU WBL WBT WBR NBU NBL NBT NBR SBU SBL SBT SBR".split()
ROWS = {
    "Traffic Volume": "volume", "Adj Flow Rate": "adj_flow", "Peak Hour Factor": "phf",
    "Percent Heavy": "heavy_pct", "Arrive On Green": "arrive_on_green", "Grp Volume": "grp_flow",
    "Grp Sat Flow": "sat_flow_per_lane", "Lane Grp Cap": "capacity", "V/C Ratio": "vc",
    "Avail Cap": "available_capacity", "HCM Platoon": "platoon_ratio", "Upstream Filter": "upstream_filter",
    "Uniform Delay": "d1", "Incr Delay": "d2", "Initial Q Delay": "d3", "LnGrp Delay": "delay",
    "Phs Duration": "duration", "Change Period": "change", "Timer": "phase", "HCM 6th Ctrl": "intersection",
}
MANUAL = {298: 4.2}  # the one summary cell OCR missed, read from the page image
PHASE_ROWS = {"phase", "duration", "change"}


def ocr_pages(job):
    """OCR a batch of pages to JSON. Recognition strips are narrow because most cells hold a number."""
    pdf, cache, pages = job
    import logging

    import pymupdf
    from PIL import Image
    from rapidocr import RapidOCR

    logging.disable(logging.CRITICAL)
    engine = RapidOCR(params={
        "EngineConfig.onnxruntime.intra_op_num_threads": 2, "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "Global.use_cls": False, "Rec.rec_img_shape": [3, 48, 96], "Rec.rec_batch_num": 24})
    doc = pymupdf.open(pdf)
    for page in pages:
        target = Path(cache) / f"{page}.json"
        if target.exists():
            continue
        r = doc[page - 1].rect
        clip = pymupdf.Rect(r.width * 0.08, r.height * 0.04, r.width * 0.93, r.height * 0.83)
        png = doc[page - 1].get_pixmap(dpi=170, clip=clip).tobytes("png")
        image = np.array(Image.open(io.BytesIO(png)).convert("RGB"))[:, :, ::-1]
        out = engine(image, use_det=True, use_cls=False, use_rec=True)
        target.write_text(json.dumps([
            {"t": text, "b": [float(box[:, 0].min()), float(box[:, 1].min()),
                              float(box[:, 0].max()), float(box[:, 1].max())]}
            for text, box in zip(out.txts, out.boxes, strict=True)]), encoding="utf-8")


def simplify(text):
    return re.sub(r"[\s,.()/_]", "", text).lower()


LABELS = {simplify(k): v for k, v in ROWS.items()}


def number(text):
    try:
        return float(text.replace("*", "").replace(" ", "").replace(",", "").replace("O", "0"))
    except ValueError:
        return None


def parse_page(path):
    """Rebuild one report table from OCR boxes by matching row labels and right-aligned columns."""
    boxes = [{"t": b["t"], "x0": b["b"][0], "x1": b["b"][2], "y": (b["b"][1] + b["b"][3]) / 2}
             for b in json.loads(Path(path).read_text(encoding="utf-8"))]
    title = " ".join(b["t"] for b in sorted(boxes, key=lambda b: b["y"]) if b["y"] < 170)
    header = [(b["x1"], b["t"].strip().upper()) for b in boxes if b["t"].strip().upper() in MOVEMENTS]
    if not header:
        raise ValueError(f"No movement header on page {path}")
    left = min(x for x, _ in header) - 85
    page = {"page": int(Path(path).stem), "title": title, "movements": {m: {} for _, m in header},
            "phase_cells": {}, "intersection": None}
    for label in (b for b in boxes if b["x0"] < left - 25 and b["x0"] < 140):
        key = next((v for k, v in LABELS.items() if simplify(label["t"]).startswith(k)), None)
        if key is None:
            continue
        cells = [b for b in boxes if b is not label and abs(b["y"] - label["y"]) < 11 and b["x1"] > left]
        if key == "intersection":
            page["intersection"] = number(cells[0]["t"]) if cells else None
        elif key in PHASE_ROWS:
            page["phase_cells"][key] = [(c["x1"], number(c["t"])) for c in cells]
        else:
            for cell in cells:
                gap, movement = min((abs(cell["x1"] - x), m) for x, m in header)
                if gap < 32 and number(cell["t"]) is not None:
                    page["movements"][movement][key] = number(cell["t"])
    page["intersection"] = page["intersection"] or MANUAL.get(page["page"])
    return page


def phase_table(page):
    """Match durations to phase numbers, then recover any phase the OCR skipped from the ring sum."""
    cells = page["phase_cells"]
    names = {x: int(v) for x, v in cells.get("phase", []) if v}
    phases = {}
    for key in ("duration", "change"):
        for x, value in cells.get(key, []):
            near = min(names, key=lambda n: abs(n - x), default=None)
            if near is not None and abs(near - x) < 40:
                phases.setdefault(names[near], {})[key] = value
            elif key == "duration":  # a lone "1" is often missed in the header row
                phases.setdefault(1, {})[key] = value
            else:
                phases.setdefault(1, {})[key] = value
    return phases


def condition(title):
    flat = title.replace(" ", "")
    year = "2027" if "Open_Year" in flat else "2047"
    build = "no_build" if re.search(r"NoBuild|NobBuild", flat, re.I) else "build"
    return f"{year}_{build}", "AM" if "AMPeak" in flat else "PM"


def assemble(cache):
    movement_rows, phase_rows, reports = [], [], []
    previous = None
    for path in sorted(Path(cache).glob("*.json"), key=lambda p: int(p.stem)):
        page = parse_page(path)
        if len(page["movements"]) <= 2 and previous:  # overflow page: movements that did not fit
            for movement, values in page["movements"].items():
                values = {k: v for k, v in values.items() if k not in PHASE_ROWS}
                movement_rows.append({**previous, "movement": movement, "page": page["page"], **values})
            continue
        node = re.search(r"(?:^|\s)(9|14|23|28|31|34|37)\s*:", page["title"])
        cond, period = condition(page["title"])
        previous = {"condition": cond, "period": period, "signal": SIGNALS[node.group(1)]}
        reports.append({**previous, "page": page["page"], "intersection_delay": page["intersection"]})
        for movement, values in page["movements"].items():
            movement_rows.append({**previous, "movement": movement, "page": page["page"], **values})
        for number_, values in sorted(phase_table(page).items()):
            phase_rows.append({**previous, "phase": number_, **values})
    return pd.DataFrame(movement_rows), pd.DataFrame(phase_rows), pd.DataFrame(reports)


def verify(movements, phases, reports):
    """Return rows whose printed arithmetic does not reconcile."""
    problems = []
    g = movements[(movements.grp_flow > 0) & movements.capacity.notna()]
    vc = g.grp_flow / g.capacity
    problems += [("v/c", *r) for r in g[(vc - g.vc).abs() > 0.012][
        ["condition", "period", "signal", "movement", "page", "grp_flow", "capacity", "vc"]].values.tolist()]
    total = g.d1 + g.d2 + g.d3.fillna(0)
    problems += [("d1+d2+d3", *r) for r in g[(total - g.delay).abs() > 0.16][
        ["condition", "period", "signal", "movement", "page", "d1", "d2", "delay"]].values.tolist()]
    for key, p in phases.groupby(["condition", "period", "signal"]):
        d = p.set_index("phase").duration
        pairs = [((1, 2), (5, 6)), ((3, 4), (7, 8))]
        if key[2] == "state_bridge":  # split-phased: the two side legs run one after the other
            pairs = pairs[:1]
        for a, b in pairs:
            ra, rb = sum(d.get(i, 0) for i in a), sum(d.get(i, 0) for i in b)
            if abs(ra - rb) > 0.25:
                problems.append(("ring", *key, a, ra, b, rb))
    if len(reports) != 54 or reports.duplicated(["condition", "period", "signal"]).any():
        problems.append(("reports", len(reports)))
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf")
    parser.add_argument("--cache", default="ocr_cache")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    Path(args.cache).mkdir(exist_ok=True)
    if args.pdf:
        jobs = [(args.pdf, args.cache, PAGES[i::args.workers]) for i in range(args.workers)]
        with ProcessPoolExecutor(args.workers) as pool:
            list(pool.map(ocr_pages, jobs))
    movements, phases, reports = assemble(args.cache)
    problems = verify(movements, phases, reports)
    print(f"{len(reports)} reports, {len(movements)} movements, {len(phases)} phases, {len(problems)} problems")
    for p in problems:
        print("  ", p)
    movements.to_csv(DATA / "synchro_lane_groups.csv", index=False)
    phases.to_csv(DATA / "synchro_phases.csv", index=False)
    reports.to_csv(DATA / "synchro_reports.csv", index=False)


if __name__ == "__main__":
    main()
