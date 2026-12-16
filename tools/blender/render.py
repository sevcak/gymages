"""Render one exercise to SVG.  blender -b --python tools/blender/render.py -- <pose> [out.svg]"""
import importlib

import bpy
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import kit  # noqa: E402
import poses  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
name = args[0]
out = args[1] if len(args) > 1 else str(kit.ROOT / "assets" / "blender" / f"{name}.svg")
pathlib.Path(out).parent.mkdir(parents=True, exist_ok=True)

body, rig = kit.load()
if name == "rest":
    info = {b: [round(c, 3) for c in kit.joint(rig, b)] for b in (
        "root", "pelvis.L", "upperleg01.L", "lowerleg01.L", "foot.L", "spine05", "spine01", "neck01", "head",
        "clavicle.L", "shoulder01.L", "upperarm01.L", "lowerarm01.L", "wrist.L")}
    print("REST", json.dumps(info))
    cam_spec = dict(yaw=float(os.environ.get("REST_YAW", "-30")))
else:
    cam_spec = poses.find(name)(rig)
cam = kit.camera(cam_spec.get("yaw", -30), cam_spec.get("pitch", 4), target=cam_spec.get("target", (0, 0, 0.95)))
gp = kit.lineart()
raw = kit.strokes(gp, cam)
raw = kit.groove_reclass(raw, bpy.data.objects.get("Grooves"))
raw = kit.drop_face_specks(raw, body, cam, rig)
raw = kit.mitten_hands(raw, body, cam, rig)
raw = kit.clear_under_garment(raw, body)
if os.environ.get("GEAR_LINES", "1") != "0":
    raw = kit.split_gear(raw, body)       # needs the 3D points: before split_hands, which keeps only 2D
layers = kit.split_hands(raw, rig)
n = kit.export_svg(layers, out)
dbg = pathlib.Path(out).parent / "_debug"
dbg.mkdir(exist_ok=True)
for side, win in kit.hand_windows(rig, cam).items():
    kit.export_svg(layers, dbg / f"{name}_hand_{side}.svg", window=win, stroke_scale=4.0)
if name != "rest" and os.environ.get("AUDIT", "1") != "0":
    import audit  # noqa: E402
    audit.run(name, body, cam, rig, dbg)
print("DONE", name, {k: len(v) for k, v in layers.items()}, "paths", n, out)
