"""Photo-reference pose batch: free-exercise-db photos -> SAM 3D Body (ComfyUI) -> athlete pose -> review sheets.

    python tools/photo_batch.py [slug ...]        # default: every slug in refs/photos/mapping.json

Steps are cached (skipped when their output exists), so the batch can be re-run after a failure.
  refs/photos/<slug>_<i>.jpg           downloaded photo (i = 0 start, 1 end)
  build/poses/<slug>_<i>.glb, _overlay SAM 3D Body fit (ComfyUI)
  build/mhr/<slug>_<i>.json/_side/_34  posed athlete: numbers + shaded renders (Blender)
  build/review/<slug>.png              photo | fit | athlete side | athlete 3/4, one row per frame
  build/review/summary.json            per frame: limb error vs source, knee/elbow flexion, failures
"""
import json
import os
import pathlib
import subprocess
import sys
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "comfy"))
import client  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
from blender_path import find_blender  # noqa: E402

BLENDER = find_blender() or "blender"  # $BLENDER, PATH, Steam or blender.org install
RAW = "https://raw.githubusercontent.com/yuhonas/free-exercise-db/main/exercises/{id}/{i}.jpg"
FEDB = "https://raw.githubusercontent.com/yuhonas/free-exercise-db/main/exercises/{path}"
COMMONS = "https://commons.wikimedia.org/wiki/Special:FilePath/{name}"
PHOTOS, POSES, MHR, REVIEW = (ROOT / p for p in ("refs/photos", "build/poses", "build/mhr", "build/review"))


def sh(*cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def fetch_photos(slug, ex_id, files=None):
    """Start/end images: free-exercise-db `ex_id` (0.jpg, 1.jpg), or `files` = two local paths relative to
    refs/photos (Everkinetic drawings, own photos), or remote refs "fedb:<id>/<n>.jpg" / "commons:<File name>" / "url:<https://...>"
    that are downloaded on demand."""
    out = []
    for i in (0, 1):
        jpg = PHOTOS / f"{slug}_{i}.jpg"
        if not jpg.exists():
            src = files[i] if files else None
            if src and src.startswith(("fedb:", "commons:", "url:")):
                # remote source, downloaded on demand (third-party photos are not stored in the repo)
                kind, name = src.split(":", 1)
                url = {"fedb": lambda: FEDB.format(path=name), "url": lambda: name,
                       "commons": lambda: COMMONS.format(name=urllib.parse.quote(name))}[kind]()
                req = urllib.request.Request(url, headers={"User-Agent": "gymages/1.0"})
                tmp = PHOTOS / f"{slug}_{i}.src{pathlib.Path(urllib.parse.urlparse(name).path).suffix or '.jpg'}"
                tmp.write_bytes(urllib.request.urlopen(req, timeout=60).read())
                # same flatten + padding as local files, so poses match the ones made from the old local copies
                sh("magick", tmp, "-background", "white", "-flatten", "-bordercolor", "white", "-border", "40", jpg)
                tmp.unlink()
            elif files:
                # flatten transparency and pad: line drawings need a white background and some margin
                sh("magick", PHOTOS / files[i], "-background", "white", "-flatten", "-bordercolor", "white",
                   "-border", "40", jpg)
            else:
                jpg.write_bytes(urllib.request.urlopen(RAW.format(id=ex_id, i=i), timeout=60).read())
        png = ROOT / "build" / "refs" / f"photo_{slug}_{i}.png"
        png.parent.mkdir(parents=True, exist_ok=True)
        if not png.exists():
            sh("magick", jpg, png)
        out.append(png)
    return out


def sam3d(slug, i, png):
    glb = POSES / f"{slug}_{i}.glb"
    if not glb.exists():
        hist = client.run(client.pose_graph(client.upload_image(png), prefix=f"gymages/pose_{slug}_{i}"))
        for nid, items in client.outputs(hist).items():
            for it in items:
                ext = pathlib.Path(it["filename"]).suffix
                client.fetch(it, POSES / (f"{slug}_{i}_overlay{ext}" if nid == "save_r" else f"{slug}_{i}{ext}"))
    return glb


def sheet(slug, note):
    rows = []
    for i in (0, 1):
        tiles = [ROOT / "build" / "refs" / f"photo_{slug}_{i}.png", POSES / f"{slug}_{i}_overlay.png",
                 MHR / f"{slug}_{i}_side.png", MHR / f"{slug}_{i}_34.png"]
        args = []
        for t in tiles:
            if t.exists():
                args += ["(", t, "-resize", "400x400", "-background", "white", "-gravity", "center",
                         "-extent", "400x400", ")"]
            else:
                args += ["(", "-size", "400x400", "xc:#f0c0c0", ")"]
        row = REVIEW / f".{slug}_{i}.png"
        sh("magick", *args, "+append", row)
        rows.append(row)
    title = f"{slug}   ({'start' } / {'end'})" + (f"   NOTE: {note}" if note else "")
    sh("magick", *rows, "-append", "-gravity", "NorthWest", "-background", "white", "-splice", "0x30",
       "-pointsize", "20", "-fill", "black", "-annotate", "+8+4",
       title + "   |  photo  |  SAM 3D fit  |  athlete side  |  athlete 3/4", REVIEW / f"{slug}.png")
    for r in rows:
        r.unlink()


def main(slugs):
    mapping = {k: v for k, v in json.loads((PHOTOS / "mapping.json").read_text()).items() if not k.startswith("_")}
    slugs = slugs or list(mapping)
    for d in (POSES, MHR, REVIEW):
        d.mkdir(parents=True, exist_ok=True)
    todo = []
    for slug in slugs:
        if not (mapping[slug].get("id") or mapping[slug].get("files")):
            print("NO PHOTOS", slug, mapping[slug].get("note", ""), flush=True)
            continue
        try:
            pngs = fetch_photos(slug, mapping[slug].get("id"), mapping[slug].get("files"))
        except Exception as e:
            print("DOWNLOAD FAIL", slug, mapping[slug].get("id"), e, flush=True)
            continue
        for i, png in enumerate(pngs):
            try:
                glb = sam3d(slug, i, png)
                if not (MHR / f"{slug}_{i}.json").exists():
                    e = mapping[slug]
                    todo.append(f"{glb}::{e.get('level', 'none')}::{e.get('pitch', 0)}")
                print("SAM3D ok", slug, i, flush=True)
            except Exception as e:      # no person found, ComfyUI error, ...
                print("SAM3D FAIL", slug, i, str(e)[:300], flush=True)
    for k in range(0, len(todo), 12):   # one Blender process per 12 poses
        r = subprocess.run([str(BLENDER), "-b", "--python", str(ROOT / "tools/blender/pose_from_mhr.py"), "--",
                            *map(str, todo[k:k + 12])], capture_output=True, text=True, encoding="utf-8", errors="replace")
        for line in r.stdout.splitlines():
            if line.startswith("MHR_FAIL"):
                print(line, flush=True)
        print("BLENDER batch", k // 12 + 1, "of", (len(todo) + 11) // 12, flush=True)
    summary = {}
    for slug in slugs:
        sheet(slug, mapping[slug].get("note"))
        for i in (0, 1):
            j = MHR / f"{slug}_{i}.json"
            if not j.exists():
                summary[f"{slug}_{i}"] = dict(failed=True)
                continue
            d = json.loads(j.read_text())
            v = d["vs_source"]
            summary[f"{slug}_{i}"] = dict(
                limb_err_max=max(x for k, x in v.items() if isinstance(x, float) and k != "trunk"),
                trunk_err=v["trunk"],
                knee=[v["knee_flex.L"]["rig"], v["knee_flex.R"]["rig"]],
                elbow=[v["elbow_flex.L"]["rig"], v["elbow_flex.R"]["rig"]])
    (REVIEW / "summary.json").write_text(json.dumps(summary, indent=1))
    bad = [k for k, s in summary.items() if s.get("failed") or s["limb_err_max"] > 3]
    print("DONE", len(summary), "frames;", len(bad), "need attention:", bad, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
