#!/usr/bin/env python3
"""Godot's layout of a generated widget against Unreal's, widget by widget.

Unreal's side is the plugin's Slate-faithful HTML preview (tools/json_to_html.py, checked to 1 px
against UE 5.3 renders), measured in headless Chrome by the plugin's tools/measure_preview.py.
Godot's side is the geometry godot-harness/render.gd writes. Names are shared, both come from bhui.

    python3 tools/compare_godot.py BH_ReportScreen --geometry out/render/BH_ReportScreen.geometry.json
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_UNREAL = os.path.join(os.path.dirname(REPO), "unreal-plugin")
DEFAULT_SIZE = "1920x1080"
DEFAULT_TOLERANCE = 1.0


def preview_rects(unreal, asset, size):
    sys.path.insert(0, os.path.join(unreal, "tools"))
    import measure_preview  # noqa: E402  (the plugin's tool)
    chrome = measure_preview.find_chrome()
    if not chrome:
        raise SystemExit("no Chrome/Chromium found")
    with tempfile.TemporaryDirectory() as tmp:
        html = os.path.join(tmp, asset + ".html")
        subprocess.run([sys.executable, os.path.join(unreal, "tools", "json_to_html.py"),
                        os.path.join(unreal, "widgets", asset + ".json"), "--size", size, "-o", html],
                       check=True, capture_output=True)
        return measure_preview.collect_rects(html, chrome)


def compare(preview, godot):
    rows = []
    for name, r in preview.items():
        mine = godot.get(name)
        theirs = (r["x"], r["y"], r["width"], r["height"])
        if mine is None:
            rows.append((float("inf"), name, theirs, None))
            continue
        rows.append((max(abs(a - b) for a, b in zip(theirs, mine)), name, theirs, tuple(mine)))
    rows += [(float("inf"), name, None, tuple(g)) for name, g in godot.items() if name not in preview]
    return sorted(rows, key=lambda row: -row[0])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("asset")
    ap.add_argument("--geometry", required=True)
    ap.add_argument("--unreal", default=DEFAULT_UNREAL)
    ap.add_argument("--size", default=DEFAULT_SIZE)
    ap.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE)
    ap.add_argument("--show", type=int, default=15)
    args = ap.parse_args(argv)
    with open(args.geometry, encoding="utf-8") as fh:
        godot = json.load(fh)
    rows = compare(preview_rects(args.unreal, args.asset, args.size), godot)
    within = sum(1 for r in rows if r[0] <= args.tolerance)
    fmt = lambda r: "-" if r is None else "%.1f,%.1f %.1fx%.1f" % r  # noqa: E731
    for delta, name, theirs, mine in rows[:args.show]:
        print("%7.1f  %-22s unreal %-26s godot %s" % (delta, name, fmt(theirs), fmt(mine)))
    print("%d of %d widgets within %.1f px" % (within, len(rows), args.tolerance))
    return 0 if within == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
