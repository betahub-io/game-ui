"""bhui command line.

    python3 -m bhui check                        # portability rules over ui/
    python3 -m bhui umg --out DIR                # write the Unreal markup
    python3 -m bhui umg-gate --unreal PATH       # output compiles to the plugin's committed JSON
    python3 -m bhui godot --out DIR              # write the Godot scenes
    python3 -m bhui vectors --out DIR            # copy the behaviour vectors every engine's tests read
    python3 -m bhui migrate-umg --unreal PATH    # one-off: Unreal markup -> ui/
"""

import argparse
import glob
import os
import shutil
import sys

from . import project

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_UNREAL = os.path.join(os.path.dirname(HERE), "unreal-plugin")
VECTORS_DIR = os.path.join(HERE, "vectors")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bhui")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    umg = sub.add_parser("umg")
    umg.add_argument("--out", required=True)
    gate = sub.add_parser("umg-gate")
    gate.add_argument("--unreal", default=DEFAULT_UNREAL)
    godot = sub.add_parser("godot")
    godot.add_argument("--out", required=True)
    vectors = sub.add_parser("vectors")
    vectors.add_argument("--out", required=True)
    mig = sub.add_parser("migrate-umg")
    mig.add_argument("--unreal", default=DEFAULT_UNREAL)
    args = ap.parse_args(argv)

    if args.cmd == "migrate-umg":
        for path in project.migrate(args.unreal):
            print("wrote", os.path.relpath(path))
        return 0
    if args.cmd == "vectors":
        os.makedirs(args.out, exist_ok=True)
        for path in sorted(glob.glob(os.path.join(VECTORS_DIR, "*.json"))):
            print("wrote", shutil.copy(path, args.out))
        return 0
    proj = project.Project.load()
    if args.cmd == "check":
        proj.check()
        print("ok: %d assets" % len(proj.assets))
    elif args.cmd == "umg":
        for path in proj.write_umg(args.out):
            print("wrote", path)
    elif args.cmd == "umg-gate":
        stale = proj.umg_gate(args.unreal)
        for line in stale:
            print(line)
        if stale:
            return 1
        print("ok: generated UMG markup compiles to the committed JSON and styles")
    elif args.cmd == "godot":
        from . import godot as godot_backend
        for path in godot_backend.write(proj, args.out):
            print("wrote", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
