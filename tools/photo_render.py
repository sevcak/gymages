"""Final line-art renders for the photo-posed exercises, with equipment, plus review sheets.

    python tools/photo_render.py [--frames 1] [--jobs 4] [slug ...]

-> build/photo_art/<slug>_<frame>.svg (+ .png on dark grey), build/photo_art/review/<slug>.png
   (photo | line art per frame), build/photo_art/log/<slug>_<frame>.log
Cached: an existing SVG is skipped (delete it to re-render).
"""
import concurrent.futures as cf
import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from blender_path import find_blender  # noqa: E402

BLENDER = find_blender() or "blender"  # $BLENDER, PATH, Steam or blender.org install
OUT = ROOT / "build" / "photo_art"


def render(slug, frame):
    svg = OUT / f"{slug}_{frame}.svg"
    log = OUT / "log" / f"{slug}_{frame}.log"
    if not svg.exists():
        env = dict(os.environ, AUDIT="0")
        r = subprocess.run([str(BLENDER), "-b", "--python", str(ROOT / "tools/blender/render.py"), "--",
                            f"photo:{slug}:{frame}", str(svg)], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        log.write_text(r.stdout + r.stderr, encoding="utf-8")
        if not svg.exists():
            return slug, frame, "FAIL"
    png = svg.with_suffix(".png")
    subprocess.run(["rsvg-convert", "-w", "600", "-b", "#2b2b2b", str(svg), "-o", str(png)], check=True)
    return slug, frame, "ok"


def sheet(slug, frames):
    tiles = []
    for f in frames:
        photo = ROOT / "build" / "refs" / f"photo_{slug}_{f}.png"
        art = OUT / f"{slug}_{f}.png"
        prev = OUT / os.environ.get("PREV", "round1") / f"{slug}_{f}.png"   # previous round, for comparison
        for t in (photo, prev, art) if prev.exists() else (photo, art):
            if t.exists():
                tiles += ["(", str(t), "-resize", "600x600", "-background", "#2b2b2b", "-gravity", "center",
                          "-extent", "600x600", ")"]
            else:
                tiles += ["(", "-size", "600x600", "xc:#803030", ")"]
    out = OUT / "review" / f"{slug}.png"
    subprocess.run(["magick", *tiles, "+append", "-gravity", "NorthWest", "-fill", "white", "-pointsize", "26",
                    "-annotate", "+10+8", slug, str(out)], check=True)


def check_builders():
    """Fail fast if poses_photo.BUILD names a builder that doesn't exist (otherwise every render dies)."""
    import ast
    src = (ROOT / "tools/blender/poses_photo.py").read_text()
    tree = ast.parse(src)
    defined = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    build = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "BUILD")
    lambdas = {a.arg for x in ast.walk(build.value) if isinstance(x, ast.Lambda) for a in x.args.args}
    used = {x.id for x in ast.walk(build.value) if isinstance(x, ast.Name)} - lambdas - {"dict"}
    if used - defined:
        sys.exit(f"poses_photo.BUILD uses undefined builders: {sorted(used - defined)}")


def main(args):
    check_builders()
    frames = [1]
    jobs = 4
    if "--frames" in args:
        i = args.index("--frames")
        frames = [int(x) for x in args[i + 1].split(",")]
        del args[i:i + 2]
    if "--jobs" in args:
        i = args.index("--jobs")
        jobs = int(args[i + 1])
        del args[i:i + 2]
    mapping = json.loads((ROOT / "refs/photos/mapping.json").read_text())
    slugs = args or [k for k, v in mapping.items() if not k.startswith("_") and (v.get("id") or v.get("files"))]
    for d in (OUT, OUT / "log", OUT / "review"):
        d.mkdir(parents=True, exist_ok=True)
    with cf.ThreadPoolExecutor(jobs) as ex:
        for slug, f, st in ex.map(lambda a: render(*a), [(s, f) for s in slugs for f in frames]):
            print("RENDER", st, slug, f, flush=True)
    for s in slugs:
        sheet(s, frames)
    print("DONE", len(slugs), flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
